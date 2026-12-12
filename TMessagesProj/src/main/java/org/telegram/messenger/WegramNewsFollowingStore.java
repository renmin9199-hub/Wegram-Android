package org.telegram.messenger;

import android.content.ContentValues;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import java.util.ArrayList;
import java.util.List;
import java.util.function.Predicate;

/** Account-scoped cache and alert receipts. All access is serialized on the following queue. */
final class WegramNewsFollowingStore extends SQLiteOpenHelper {
    static final String FILE = "wegram_news_following.db";
    private static final int POSTS_PER_OWNER = 300;
    private static final long POST_BYTES_PER_OWNER = 4L * 1024 * 1024;
    private static final int ALERTS_PER_OWNER = 4096;
    private static final String POST_ORDER = "published DESC, channel_id DESC, message_id DESC";

    WegramNewsFollowingStore() {
        super(ApplicationLoader.applicationContext, FILE, null, 1);
        setWriteAheadLoggingEnabled(true);
    }

    @Override
    public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE posts(owner_id INTEGER NOT NULL, channel_id INTEGER NOT NULL, "
                + "message_id INTEGER NOT NULL, grouped_id INTEGER NOT NULL, published INTEGER NOT NULL, "
                + "body TEXT NOT NULL, message BLOB NOT NULL, channel BLOB NOT NULL, "
                + "PRIMARY KEY(owner_id, channel_id, message_id))");
        db.execSQL("CREATE INDEX posts_date ON posts(owner_id, " + POST_ORDER + ")");
        db.execSQL("CREATE INDEX posts_album ON posts(owner_id, channel_id, grouped_id)");
        db.execSQL("CREATE TABLE alerts(owner_id INTEGER NOT NULL, channel_id INTEGER NOT NULL, "
                + "post_key TEXT NOT NULL, published INTEGER NOT NULL, PRIMARY KEY(owner_id, channel_id, post_key))");
        db.execSQL("CREATE INDEX alerts_date ON alerts(owner_id, published DESC)");
        db.execSQL("CREATE TABLE alert_floor(owner_id INTEGER PRIMARY KEY, published INTEGER NOT NULL)");
    }

    @Override
    public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
        throw new IllegalStateException("Unsupported News Following database version");
    }

    static final class Post {
        final long channelId;
        final int messageId;
        final long groupedId;
        final int published;
        final String body;
        final byte[] message;
        final byte[] channel;

        Post(long channelId, int messageId, long groupedId, int published, String body, byte[] message, byte[] channel) {
            this.channelId = channelId;
            this.messageId = messageId;
            this.groupedId = groupedId;
            this.published = published;
            this.body = body;
            this.message = message;
            this.channel = channel;
        }
    }

    boolean putPost(long owner, Post post) {
        ContentValues values = new ContentValues();
        values.put("owner_id", owner);
        values.put("channel_id", post.channelId);
        values.put("message_id", post.messageId);
        values.put("grouped_id", post.groupedId);
        values.put("published", post.published);
        values.put("body", post.body);
        values.put("message", post.message);
        values.put("channel", post.channel);
        SQLiteDatabase db = getWritableDatabase();
        if (db.insertWithOnConflict("posts", null, values, SQLiteDatabase.CONFLICT_IGNORE) != -1) {
            return true;
        }
        try (android.database.sqlite.SQLiteStatement change = db.compileStatement(
                "UPDATE posts SET body=?, message=?, channel=? WHERE owner_id=? AND channel_id=? AND message_id=? "
                        + "AND (body<>? OR message<>? OR channel<>?)")) {
            change.bindString(1, post.body);
            change.bindBlob(2, post.message);
            change.bindBlob(3, post.channel);
            change.bindLong(4, owner);
            change.bindLong(5, post.channelId);
            change.bindLong(6, post.messageId);
            change.bindString(7, post.body);
            change.bindBlob(8, post.message);
            change.bindBlob(9, post.channel);
            return change.executeUpdateDelete() > 0;
        }
    }

    String getAlbumBody(long owner, long channel, long album) {
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT body FROM posts WHERE owner_id=? AND channel_id=? AND grouped_id=? ORDER BY LENGTH(body) DESC LIMIT 1",
                new String[]{Long.toString(owner), Long.toString(channel), Long.toString(album)})) {
            return cursor.moveToFirst() ? cursor.getString(0) : "";
        }
    }

    boolean updateAlbumBody(long owner, long channel, long album, String body) {
        ContentValues values = new ContentValues();
        values.put("body", body);
        return getWritableDatabase().update("posts", values, "owner_id=? AND channel_id=? AND grouped_id=? AND body<>?",
                new String[]{Long.toString(owner), Long.toString(channel), Long.toString(album), body}) > 0;
    }

    List<Post> readPosts(long owner, int cutoff) {
        List<Post> result = new ArrayList<>();
        try (Cursor cursor = getReadableDatabase().rawQuery(
                "SELECT channel_id, message_id, grouped_id, published, body, message, channel FROM posts "
                        + "WHERE owner_id=? AND published>=? ORDER BY " + POST_ORDER,
                new String[]{Long.toString(owner), Integer.toString(cutoff)})) {
            while (cursor.moveToNext()) {
                result.add(new Post(cursor.getLong(0), cursor.getInt(1), cursor.getLong(2), cursor.getInt(3),
                        cursor.getString(4), cursor.getBlob(5), cursor.getBlob(6)));
            }
        }
        return result;
    }

    void removeNonMatching(long owner, Predicate<String> matches) {
        SQLiteDatabase db = getWritableDatabase();
        String key = Long.toString(owner);
        ArrayList<String> remove = new ArrayList<>();
        try (Cursor cursor = db.rawQuery("SELECT rowid, body FROM posts WHERE owner_id=?", new String[]{key})) {
            while (cursor.moveToNext()) {
                if (!matches.test(cursor.getString(1))) {
                    remove.add(Long.toString(cursor.getLong(0)));
                }
            }
        }
        for (String row : remove) {
            db.delete("posts", "owner_id=? AND rowid=?", new String[]{key, row});
        }
    }

    boolean reserveAlert(long owner, long channel, String key, int published) {
        SQLiteDatabase db = getWritableDatabase();
        try (Cursor cursor = db.rawQuery("SELECT published FROM alert_floor WHERE owner_id=?",
                new String[]{Long.toString(owner)})) {
            if (cursor.moveToFirst() && published <= cursor.getInt(0)) {
                return false;
            }
        }
        ContentValues values = new ContentValues();
        values.put("owner_id", owner);
        values.put("channel_id", channel);
        values.put("post_key", key);
        values.put("published", published);
        return db.insertWithOnConflict("alerts", null, values, SQLiteDatabase.CONFLICT_IGNORE) != -1;
    }

    void prune(long owner, int cutoff) {
        SQLiteDatabase db = getWritableDatabase();
        db.execSQL("DELETE FROM posts WHERE owner_id=? AND published < ?", new Object[]{owner, cutoff});
        db.execSQL("DELETE FROM posts WHERE rowid IN (SELECT rowid FROM posts WHERE owner_id=? ORDER BY "
                + POST_ORDER + " LIMIT -1 OFFSET ?)", new Object[]{owner, retainedPostCount(db, owner)});
        // Keep a durable floor when removing receipts, so replay after pruning cannot re-alert.
        int floor = cutoff - 1;
        try (Cursor cursor = db.rawQuery("SELECT published FROM alerts WHERE owner_id=? "
                        + "ORDER BY published DESC LIMIT 1 OFFSET " + ALERTS_PER_OWNER,
                new String[]{Long.toString(owner)})) {
            if (cursor.moveToFirst()) {
                floor = Math.max(floor, cursor.getInt(0));
            }
        }
        db.execSQL("INSERT OR IGNORE INTO alert_floor(owner_id, published) VALUES(?, ?)", new Object[]{owner, floor});
        db.execSQL("UPDATE alert_floor SET published=MAX(published, ?) WHERE owner_id=?", new Object[]{floor, owner});
        db.execSQL("DELETE FROM alerts WHERE owner_id=? AND published <= ?", new Object[]{owner, floor});
    }

    private static int retainedPostCount(SQLiteDatabase db, long owner) {
        long bytes = 0;
        int count = 0;
        try (Cursor cursor = db.rawQuery("SELECT length(CAST(body AS BLOB)) + length(message) + length(channel) "
                        + "FROM posts WHERE owner_id=? ORDER BY " + POST_ORDER + " LIMIT " + POSTS_PER_OWNER,
                new String[]{Long.toString(owner)})) {
            while (cursor.moveToNext()) {
                bytes += cursor.getLong(0);
                if (bytes > POST_BYTES_PER_OWNER) {
                    break;
                }
                count++;
            }
        }
        return count;
    }

    void clearOwner(long owner) {
        String[] args = {Long.toString(owner)};
        SQLiteDatabase db = getWritableDatabase();
        db.delete("posts", "owner_id=?", args);
        db.delete("alerts", "owner_id=?", args);
        db.delete("alert_floor", "owner_id=?", args);
    }
}
