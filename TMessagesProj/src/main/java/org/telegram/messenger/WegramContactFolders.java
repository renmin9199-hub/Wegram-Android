/*
 * Wegram project contribution: device-local contact folder storage and account scoping.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */

package org.telegram.messenger;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.DatabaseUtils;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.json.JSONTokener;
import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.concurrent.Executor;
import java.util.concurrent.Executors;
import java.util.function.Supplier;

/** On-device contact groups. Contact membership and sync on Telegram are independent of these rows. */
public final class WegramContactFolders {
    private static final String DATABASE_NAME = "wegram_contact_folders.db";
    private static final String FOLDERS = "contact_folders";
    private static final String MEMBERS = "contact_folder_members";
    private static final String OWNED_FOLDER = "_id = ? AND owner_id = ?";
    private static final int DATABASE_VERSION = 2;
    private static final int BACKUP_VERSION = 1;
    private static final int MAX_FOLDERS_PER_OWNER = 250;
    private static final int MAX_MEMBERS_PER_FOLDER = 10_000;
    private static final int MAX_MEMBERS_PER_OWNER = 50_000;
    public static final int MAX_NAME_LENGTH = 100;
    public static final int MAX_BACKUP_CHARS = 2 * 1024 * 1024;
    private static final Executor storage = Executors.newSingleThreadExecutor(
            task -> new Thread(task, "WegramContactFolders"));

    public static final class Folder {
        public final long id;
        public final String name;
        public final List<Long> userIds;

        private Folder(long id, String name, List<Long> userIds) {
            this.id = id;
            this.name = name;
            this.userIds = Collections.unmodifiableList(userIds);
        }
    }

    private static final class Database extends SQLiteOpenHelper {
        private Database(Context context) {
            super(context, DATABASE_NAME, null, DATABASE_VERSION);
            setWriteAheadLoggingEnabled(true);
        }

        @Override
        public void onConfigure(SQLiteDatabase db) {
            db.setForeignKeyConstraintsEnabled(true);
        }

        @Override
        public void onCreate(SQLiteDatabase db) {
            db.execSQL("CREATE TABLE " + FOLDERS + " (_id INTEGER PRIMARY KEY AUTOINCREMENT, "
                    + "owner_id INTEGER NOT NULL CHECK(owner_id > 0), name TEXT NOT NULL, sort_order INTEGER NOT NULL)");
            db.execSQL("CREATE INDEX contact_folders_owner_order ON " + FOLDERS + " (owner_id, sort_order, _id)");
            db.execSQL("CREATE TABLE " + MEMBERS + " (folder_id INTEGER NOT NULL, "
                    + "user_id INTEGER NOT NULL CHECK(user_id > 0), member_order INTEGER NOT NULL, "
                    + "PRIMARY KEY(folder_id, user_id), FOREIGN KEY(folder_id) REFERENCES " + FOLDERS + "(_id) ON DELETE CASCADE)");
            createMemberOrderIndex(db);
        }

        @Override
        public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
            if (oldVersion == 1 && newVersion == 2) {
                createMemberOrderIndex(db);
            } else {
                throw new IllegalStateException("Unsupported contact folders schema upgrade");
            }
        }

        private static void createMemberOrderIndex(SQLiteDatabase db) {
            db.execSQL("CREATE INDEX contact_folder_members_order ON " + MEMBERS + " (folder_id, member_order, user_id)");
        }
    }

    private static final class DatabaseHolder {
        private static final Database INSTANCE = new Database(ApplicationLoader.applicationContext);
    }

    private final int account;
    private final long ownerId;
    private final long session;

    private WegramContactFolders(int account, long ownerId, long session) {
        this.account = account;
        this.ownerId = ownerId;
        this.session = session;
    }

    /** Capture the account identity once for the lifetime of a screen or picker operation. */
    public static WegramContactFolders forAccount(int account) {
        if (ApplicationLoader.applicationContext == null || account != UserConfig.selectedAccount
                || account < 0 || account >= UserConfig.MAX_ACCOUNT_COUNT) {
            return null;
        }
        UserConfig config = UserConfig.getInstance(account);
        long ownerId = config.getClientUserId();
        long session = config.getLocalDataSession(ownerId);
        return ownerId > 0 && session != 0 && account == UserConfig.selectedAccount
                ? new WegramContactFolders(account, ownerId, session) : null;
    }

    public boolean isActive() {
        return account == UserConfig.selectedAccount && UserConfig.getInstance(account).getLocalDataSession(ownerId) == session;
    }

    public boolean canAssign(TLRPC.User user) {
        return user != null && isMemberId(user.id) && !UserObject.isDeleted(user) && !UserObject.isUserSelf(user);
    }

    public boolean isMemberId(long userId) {
        return DialogObject.isUserDialog(userId) && userId != ownerId;
    }

    static boolean clearDeletedOwner(long ownerId) {
        if (ownerId <= 0) return false;
        try {
            SQLiteDatabase db = DatabaseHolder.INSTANCE.getWritableDatabase();
            db.beginTransaction();
            try {
                db.delete(FOLDERS, "owner_id = ?", new String[]{decimal(ownerId)});
                db.setTransactionSuccessful();
            } finally {
                db.endTransaction();
            }
            return true;
        } catch (RuntimeException e) {
            FileLog.e("Wegram contact folders cleanup failed: " + e.getClass().getSimpleName());
            return false;
        }
    }

    static void clearDeletedOwnerAsync(long ownerId, Utilities.Callback<Boolean> completion) {
        storage.execute(() -> {
            boolean cleared = clearDeletedOwner(ownerId);
            Utilities.globalQueue.postRunnable(() -> completion.run(cleared));
        });
    }

    public void loadFolders(Utilities.Callback<List<Folder>> completion) {
        runAsync(() -> readFolders(0), completion);
    }

    /** Queue the complete operation, including any dependent reads, and return its result on the UI thread. */
    public <T> void runAsync(Supplier<T> operation, Utilities.Callback<T> completion) {
        storage.execute(() -> {
            T result = operation.get();
            AndroidUtilities.runOnUIThread(() -> completion.run(result));
        });
    }

    public List<Folder> getFolders() {
        List<Folder> folders = readFolders(0);
        return folders != null ? folders : Collections.emptyList();
    }

    public Folder getFolder(long id) {
        if (id <= 0) return null;
        List<Folder> folders = readFolders(id);
        return folders != null && !folders.isEmpty() ? folders.get(0) : null;
    }

    public long createFolder(String name, Collection<Long> userIds) {
        String normalized = normalizeName(name);
        LinkedHashSet<Long> members = contactIds(userIds);
        if (normalized == null || members == null) return 0;
        long[] created = new long[1];
        return write(db -> {
            if (ownedFolderCount(db) >= MAX_FOLDERS_PER_OWNER || !canGrowMembership(db, 0, members.size())
                    || !canSaveNewMembers(db, 0, members)) return false;
            created[0] = insertFolder(db, normalized, members, nextFolderOrder(db));
            return true;
        }) ? created[0] : 0;
    }

    public boolean updateFolder(long id, String name, Collection<Long> userIds) {
        String normalized = normalizeName(name);
        LinkedHashSet<Long> members = contactIds(userIds);
        if (id <= 0 || normalized == null || members == null) return false;
        return write(db -> {
            ContentValues values = new ContentValues();
            values.put("name", normalized);
            if (db.update(FOLDERS, values, OWNED_FOLDER, ownedFolderArgs(id)) != 1) return false;
            if (!canGrowMembership(db, memberCount(db, id), members.size()) || !canSaveNewMembers(db, id, members)) return false;
            db.delete(MEMBERS, "folder_id = ?", new String[]{decimal(id)});
            int position = 0;
            for (long member : members) {
                insertMember(db, id, member, position++);
            }
            return true;
        });
    }

    public boolean deleteFolder(long id) {
        return id > 0 && write(db -> db.delete(FOLDERS, OWNED_FOLDER, ownedFolderArgs(id)) == 1);
    }

    public boolean reorderFolders(List<Long> orderedIds) {
        LinkedHashSet<Long> ids = positiveIds(orderedIds);
        if (ids == null || ids.size() != orderedIds.size()) return false;
        return write(db -> {
            if (!loadOwnedFolderIds(db).equals(ids)) return false;
            ContentValues values = new ContentValues();
            int position = 0;
            for (long id : ids) {
                values.put("sort_order", position++);
                if (db.update(FOLDERS, values, OWNED_FOLDER, ownedFolderArgs(id)) != 1) return false;
            }
            return true;
        });
    }

    public boolean addMembers(long id, Collection<Long> userIds) {
        LinkedHashSet<Long> members = contactIds(userIds);
        if (id <= 0 || members == null) return false;
        return write(db -> {
            if (!owns(db, id) || !canSaveNewMembers(db, id, members)) return false;
            long previous = memberCount(db, id);
            long next = previous;
            for (long member : members) {
                if (!hasMember(db, id, member)) next++;
            }
            if (!canGrowMembership(db, previous, next)) return false;
            long position = nextMemberOrder(db, id);
            for (long member : members) {
                if (insertMember(db, id, member, position) != -1) position++;
            }
            return true;
        });
    }

    /** Commit the complete folder checklist for one contact, keeping unaffected member order. */
    public boolean setFoldersForMember(long userId, Collection<Long> folderIds) {
        LinkedHashSet<Long> desired = positiveIds(folderIds);
        if (!isMemberId(userId) || desired == null) return false;
        return write(db -> {
            if (!loadOwnedFolderIds(db).containsAll(desired)) return false;
            LinkedHashSet<Long> previous = new LinkedHashSet<>();
            try (Cursor cursor = db.rawQuery("SELECT m.folder_id FROM " + MEMBERS + " m JOIN " + FOLDERS
                    + " f ON f._id = m.folder_id WHERE f.owner_id = ? AND m.user_id = ?",
                    new String[]{decimal(ownerId), decimal(userId)})) {
                while (cursor.moveToNext()) previous.add(cursor.getLong(0));
            }
            for (long id : previous) {
                if (!desired.contains(id)) removeMember(db, id, userId);
            }
            for (long id : desired) {
                if (!previous.contains(id)) {
                    if (!canAssign(MessagesController.getInstance(account).getUser(userId))) return false;
                    long count = memberCount(db, id);
                    if (!canGrowMembership(db, count, count + 1)) return false;
                    insertMember(db, id, userId, nextMemberOrder(db, id));
                }
            }
            return true;
        });
    }

    /** Portable metadata only, with decimal strings for 64-bit IDs. No account session data. */
    public String exportBackup() {
        List<Folder> folders = readFolders(0);
        if (folders == null) return null;
        return encodeBackup(folders);
    }

    public String emptyBackup() {
        return encodeBackup(Collections.emptyList());
    }

    private String encodeBackup(List<Folder> folders) {
        if (folders.size() > MAX_FOLDERS_PER_OWNER) return null;
        int total = 0;
        try {
            JSONArray result = new JSONArray();
            for (Folder folder : folders) {
                total += folder.userIds.size();
                if (normalizeName(folder.name) == null || folder.userIds.size() > MAX_MEMBERS_PER_FOLDER
                        || total > MAX_MEMBERS_PER_OWNER) return null;
                JSONArray members = new JSONArray();
                for (long userId : folder.userIds) {
                    if (!isMemberId(userId)) return null;
                    members.put(decimal(userId));
                }
                result.put(new JSONObject().put("name", folder.name).put("userIds", members));
            }
            String json = new JSONObject().put("version", BACKUP_VERSION)
                    .put("ownerId", decimal(ownerId)).put("folders", result).toString();
            return isActive() && json.length() <= MAX_BACKUP_CHARS ? json : null;
        } catch (JSONException e) {
            return null;
        }
    }

    private List<Folder> parseBackup(String json) {
        if (!isActive() || json == null || json.length() > MAX_BACKUP_CHARS) return null;
        ArrayList<Folder> imported = new ArrayList<>();
        try {
            JSONTokener reader = new JSONTokener(json);
            if (!(reader.nextValue() instanceof JSONObject backup) || reader.nextClean() != 0 || backup.length() != 3
                    || !Integer.valueOf(BACKUP_VERSION).equals(backup.get("version"))
                    || !decimal(ownerId).equals(backup.get("ownerId"))) return null;
            JSONArray folders = backup.getJSONArray("folders");
            if (folders.length() > MAX_FOLDERS_PER_OWNER) return null;
            int importedMembers = 0;
            for (int i = 0; i < folders.length(); i++) {
                JSONObject folder = folders.getJSONObject(i);
                if (folder.length() != 2) return null;
                Object rawName = folder.get("name");
                String name = rawName instanceof String ? normalizeName((String) rawName) : null;
                if (name == null) return null;
                JSONArray users = folder.getJSONArray("userIds");
                importedMembers += users.length();
                if (users.length() > MAX_MEMBERS_PER_FOLDER || importedMembers > MAX_MEMBERS_PER_OWNER) return null;
                ArrayList<Long> members = new ArrayList<>(users.length());
                for (int k = 0; k < users.length(); k++) {
                    Object value = users.get(k);
                    if (!(value instanceof String)) return null;
                    long member = Long.parseLong((String) value);
                    if (!isMemberId(member) || !decimal(member).equals(value)) return null;
                    members.add(member);
                }
                if (new LinkedHashSet<>(members).size() != members.size()) return null;
                imported.add(new Folder(0, name, members));
            }
        } catch (JSONException | NumberFormatException | StackOverflowError e) {
            // The malformed backup can contain personal labels and IDs. Do not log its contents.
            return null;
        }
        return imported;
    }

    /** Restore after explicit user selection. Imported folders append without replacing existing ones. */
    public boolean restoreBackup(String json) {
        List<Folder> imported = parseBackup(json);
        if (imported == null) return false;
        if (imported.isEmpty()) return true;
        return write(db -> {
            List<Folder> existing = queryFolders(db, 0);
            List<Folder> merged = new ArrayList<>(existing);
            int count = existing.size();
            long memberCount = ownedMemberCount(db);
            long order = nextFolderOrder(db);
            for (Folder folder : imported) {
                int duplicate = -1;
                for (int i = 0; i < existing.size(); i++) {
                    Folder other = existing.get(i);
                    if (other.name.equals(folder.name) && other.userIds.equals(folder.userIds)) {
                        duplicate = i;
                        break;
                    }
                }
                if (duplicate < 0) {
                    memberCount += folder.userIds.size();
                    if (++count > MAX_FOLDERS_PER_OWNER || memberCount > MAX_MEMBERS_PER_OWNER) return false;
                    merged.add(folder);
                    insertFolder(db, folder.name, folder.userIds, order++);
                } else {
                    // A backup can contain identical but distinct folders. Match each local one only once.
                    existing.remove(duplicate);
                }
            }
            // The same encoder enforces the combined backup limit before the transaction commits.
            return encodeBackup(merged) != null;
        });
    }

    private List<Folder> readFolders(long id) {
        if (!isActive()) return null;
        try {
            List<Folder> folders = queryFolders(DatabaseHolder.INSTANCE.getReadableDatabase(), id);
            return isActive() ? Collections.unmodifiableList(folders) : null;
        } catch (RuntimeException e) {
            FileLog.e("Wegram contact folders read failed: " + e.getClass().getSimpleName());
            return null;
        }
    }

    private List<Folder> queryFolders(SQLiteDatabase db, long id) {
        ArrayList<Folder> folders = new ArrayList<>();
        String sql = "SELECT f._id, f.name, m.user_id FROM " + FOLDERS + " f LEFT JOIN " + MEMBERS
                + " m ON f._id = m.folder_id WHERE f.owner_id = ?" + (id == 0 ? "" : " AND f._id = ?")
                + " ORDER BY f.sort_order, f._id, m.member_order, m.user_id";
        String[] args = id == 0 ? new String[]{decimal(ownerId)} : new String[]{decimal(ownerId), decimal(id)};
        try (Cursor cursor = db.rawQuery(sql, args)) {
            long current = 0;
            ArrayList<Long> members = null;
            while (cursor.moveToNext()) {
                if (cursor.getLong(0) != current) {
                    current = cursor.getLong(0);
                    members = new ArrayList<>();
                    folders.add(new Folder(current, cursor.getString(1), members));
                }
                if (members != null && !cursor.isNull(2)) members.add(cursor.getLong(2));
            }
        }
        return folders;
    }

    private interface Mutation {
        boolean run(SQLiteDatabase db);
    }

    private boolean write(Mutation mutation) {
        if (!isActive()) return false;
        try {
            SQLiteDatabase db = DatabaseHolder.INSTANCE.getWritableDatabase();
            db.beginTransaction();
            try {
                if (!isActive() || !mutation.run(db) || !isActive()) return false;
                db.setTransactionSuccessful();
            } finally {
                db.endTransaction();
            }
            return true;
        } catch (RuntimeException e) {
            FileLog.e("Wegram contact folders write failed: " + e.getClass().getSimpleName());
            return false;
        }
    }

    private long insertFolder(SQLiteDatabase db, String name, Collection<Long> members, long order) {
        ContentValues values = new ContentValues();
        values.put("owner_id", ownerId);
        values.put("name", name);
        values.put("sort_order", order);
        long id = db.insertOrThrow(FOLDERS, null, values);
        int position = 0;
        for (long userId : members) insertMember(db, id, userId, position++);
        return id;
    }

    private static long insertMember(SQLiteDatabase db, long id, long userId, long order) {
        ContentValues values = new ContentValues();
        values.put("folder_id", id);
        values.put("user_id", userId);
        values.put("member_order", order);
        return db.insertWithOnConflict(MEMBERS, null, values, SQLiteDatabase.CONFLICT_IGNORE);
    }

    private static void removeMember(SQLiteDatabase db, long id, long userId) {
        db.delete(MEMBERS, "folder_id = ? AND user_id = ?", new String[]{decimal(id), decimal(userId)});
    }

    private long ownedFolderCount(SQLiteDatabase db) {
        return DatabaseUtils.longForQuery(db, "SELECT COUNT(*) FROM " + FOLDERS + " WHERE owner_id = ?",
                new String[]{decimal(ownerId)});
    }

    private long ownedMemberCount(SQLiteDatabase db) {
        return DatabaseUtils.longForQuery(db, "SELECT COUNT(*) FROM " + MEMBERS + " m JOIN " + FOLDERS
                + " f ON f._id = m.folder_id WHERE f.owner_id = ?", new String[]{decimal(ownerId)});
    }

    private static long memberCount(SQLiteDatabase db, long id) {
        return DatabaseUtils.longForQuery(db, "SELECT COUNT(*) FROM " + MEMBERS + " WHERE folder_id = ?",
                new String[]{decimal(id)});
    }

    private boolean canGrowMembership(SQLiteDatabase db, long previous, long next) {
        // Existing folders remain editable even when imported with a previous, unbounded build.
        return next <= previous || next <= MAX_MEMBERS_PER_FOLDER
                && ownedMemberCount(db) + next - previous <= MAX_MEMBERS_PER_OWNER;
    }

    private static boolean hasMember(SQLiteDatabase db, long id, long userId) {
        return DatabaseUtils.longForQuery(db, "SELECT COUNT(*) FROM " + MEMBERS + " WHERE folder_id = ? AND user_id = ?",
                new String[]{decimal(id), decimal(userId)}) != 0;
    }

    private long nextFolderOrder(SQLiteDatabase db) {
        return DatabaseUtils.longForQuery(db, "SELECT COALESCE(MAX(sort_order), -1) + 1 FROM " + FOLDERS
                + " WHERE owner_id = ?", new String[]{decimal(ownerId)});
    }

    private static long nextMemberOrder(SQLiteDatabase db, long id) {
        return DatabaseUtils.longForQuery(db, "SELECT COALESCE(MAX(member_order), -1) + 1 FROM " + MEMBERS
                + " WHERE folder_id = ?", new String[]{decimal(id)});
    }

    private boolean owns(SQLiteDatabase db, long id) {
        return DatabaseUtils.longForQuery(db, "SELECT COUNT(*) FROM " + FOLDERS + " WHERE " + OWNED_FOLDER,
                ownedFolderArgs(id)) == 1;
    }

    private LinkedHashSet<Long> loadOwnedFolderIds(SQLiteDatabase db) {
        LinkedHashSet<Long> ids = new LinkedHashSet<>();
        try (Cursor cursor = db.rawQuery("SELECT _id FROM " + FOLDERS + " WHERE owner_id = ?", new String[]{decimal(ownerId)})) {
            while (cursor.moveToNext()) ids.add(cursor.getLong(0));
        }
        return ids;
    }

    private String[] ownedFolderArgs(long id) {
        return new String[]{decimal(id), decimal(ownerId)};
    }

    private LinkedHashSet<Long> contactIds(Collection<Long> source) {
        LinkedHashSet<Long> ids = positiveIds(source);
        return ids == null || ids.contains(ownerId) ? null : ids;
    }

    private boolean canSaveNewMembers(SQLiteDatabase db, long folderId, Collection<Long> members) {
        MessagesController users = MessagesController.getInstance(account);
        for (long userId : members) {
            if (canAssign(users.getUser(userId))) continue;
            // Stored IDs can become unavailable. Keep them until the owner explicitly removes them.
            if (folderId == 0 || !hasMember(db, folderId, userId)) {
                return false;
            }
        }
        return true;
    }

    private static LinkedHashSet<Long> positiveIds(Collection<Long> source) {
        if (source == null) return null;
        LinkedHashSet<Long> ids = new LinkedHashSet<>();
        for (Long id : source) {
            if (id == null || id <= 0) return null;
            ids.add(id);
        }
        return ids;
    }

    private static String normalizeName(String value) {
        if (value == null) return null;
        String name = value.trim();
        return name.isEmpty() || name.length() > MAX_NAME_LENGTH ? null : name;
    }

    private static String decimal(long id) {
        return Long.toString(id);
    }
}
