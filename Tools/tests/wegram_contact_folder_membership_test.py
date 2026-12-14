"""Exercise the actual contact-folder eligibility and owner/session filters using Java stubs."""

import argparse
from pathlib import Path
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

def block(source, signature):
    start = source.index(signature)
    end = source.index("{", start)
    depth = 1
    while depth:
        end += 1
        depth += (source[end] == "{") - (source[end] == "}")
    return source[start:end + 1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"
    store = (root / "messenger/WegramContactFolders.java").read_text(encoding="utf-8")
    editor = (root / "ui/WegramContactFoldersActivity.java").read_text(encoding="utf-8")
    contacts = (root / "ui/ContactsActivity.java").read_text(encoding="utf-8")
    search = (root / "ui/Adapters/ContactHistorySearchAdapter.java").read_text(encoding="utf-8")

    assert "store.canAssign" in block(editor, "private void addUser(")
    assert "store.canAssign" in block(editor, "private int addMembers(")
    assert "store.canAssign" in block(editor, "protected void fillItems(")
    assert "canSaveNewMembers" in block(store, "public boolean updateFolder(")
    assert "contactFolderStore.canAssign" in block(contacts, "private boolean canAssignContactFolder(")
    assert "search(query, members)" in block(contacts, "private void searchContactResults(")
    assert "matchesFolder(dialogId)" in block(search, "private int appendPage(")

    check_sqlite_migration(store)
    limits = re.findall(r"(?:private|public) static final int MAX_(?:MEMBERS_PER_\w+|NAME_LENGTH) = [\d_]+;", store)
    assert "parseBackup(json)" in block(store, "public boolean restoreBackup(")
    assert "normalizeName(" in block(store, "private List<Folder> parseBackup(")
    assert "encodeBackup(merged)" in block(store, "public boolean restoreBackup(")
    code = JAVA.replace("/* STORE */", "\n".join(block(store, signature) for signature in (
        "private WegramContactFolders(int account", "public static WegramContactFolders forAccount(",
        "public boolean isActive(", "public boolean canAssign(", "public boolean isMemberId(",
        "private boolean canSaveNewMembers(", "private static boolean hasMember(", "private long ownedMemberCount(",
        "private boolean canGrowMembership(", "private static String normalizeName(",
    )) + "\n" + "\n".join(limits))
    code = code.replace("/* SEARCH */", "\n".join(block(search, signature) for signature in (
        "private boolean matchesFolder(", "public boolean canOpenDialog(", "public boolean canOpenUser(",
    )))
    suffix = ".exe" if (args.jdk / "bin/javac.exe").exists() else ""
    with TemporaryDirectory() as tmp:
        source = Path(tmp) / "MembershipHarness.java"
        source.write_text(code, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin" / ("javac" + suffix)), "-encoding", "UTF-8", "-d", tmp, str(source)], check=True)
        subprocess.run([str(args.jdk / "bin" / ("java" + suffix)), "-cp", tmp, "MembershipHarness"], check=True)


def check_sqlite_migration(source):
    names = dict(re.findall(r'private static final String (FOLDERS|MEMBERS) = "([^"]+)";', source))

    def sql(statements):
        return ["".join(text or names[name] for text, name in re.findall(
            r'"([^"]*)"|\b(FOLDERS|MEMBERS)\b', statement))
            for statement in re.findall(r"db\.execSQL\((.*?)\);", statements, re.S)]

    schema = sql(block(source, "public void onCreate("))
    migration = sql(block(source, "private static void createMemberOrderIndex("))
    assert "oldVersion == 1 && newVersion == 2" in block(source, "public void onUpgrade(")
    assert "createMemberOrderIndex(db)" in block(source, "public void onUpgrade(")
    with sqlite3.connect(":memory:") as db:
        db.execute("PRAGMA foreign_keys=ON")
        for statement in schema:
            db.execute(statement)
        db.executemany("INSERT INTO contact_folders VALUES (?, ?, ?, ?)",
                       [(1, 11, "Family", 0), (2, 22, "Friends", 0), (3, 11, "Work", 1)])
        db.executemany("INSERT INTO contact_folder_members VALUES (?, ?, ?)",
                       [(1, 60, 1), (1, 70, 0), (2, 80, 0), (3, 90, 0)])
        before = db.execute("SELECT * FROM contact_folder_members ORDER BY folder_id, member_order, user_id").fetchall()
        for statement in migration:
            db.execute(statement)
        assert db.execute("SELECT * FROM contact_folder_members ORDER BY folder_id, member_order, user_id").fetchall() == before
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        plan = db.execute("EXPLAIN QUERY PLAN SELECT user_id FROM contact_folder_members "
                          "WHERE folder_id=1 ORDER BY member_order, user_id").fetchall()
        assert any("contact_folder_members_order" in detail for _, _, _, detail in plan)
        db.execute("DELETE FROM contact_folders WHERE owner_id=11")
        assert db.execute("SELECT * FROM contact_folder_members").fetchall() == [(2, 80, 0)]
    print("PASS contact-folder version 1 SQLite upgrade preserves ordering and owner-scoped cascade deletion.")


JAVA = r'''
import java.util.*;

public final class MembershipHarness {
    static int checks;
    static void check(boolean ok) { if (!ok) throw new AssertionError(++checks); ++checks; }
    static final class TLRPC {
        static final class User {
            final long id; final boolean contact; final boolean bot; boolean deleted, self;
            User(long id, boolean contact, boolean bot) { this.id=id; this.contact=contact; this.bot=bot; }
        }
    }
    static final class UserObject {
        static boolean isDeleted(TLRPC.User u) { return u.deleted; }
        static boolean isUserSelf(TLRPC.User u) { return u.self; }
    }
    static final class UserConfig {
        static final int MAX_ACCOUNT_COUNT=2;
        static int selectedAccount;
        static final UserConfig[] accounts={new UserConfig(11), new UserConfig(22)};
        static UserConfig getInstance(int slot) { return accounts[slot]; }
        long owner, session=1;
        UserConfig(long owner) { this.owner=owner; }
        long getClientUserId() { return owner; }
        long getLocalDataSession(long user) { return owner==user ? session : 0; }
    }
    static final class ApplicationLoader { static final Object applicationContext=new Object(); }
    static final class DialogObject {
        static boolean isUserDialog(long id) { return id > 0 && (id & 0x6000000000000000L) == 0; }
    }
    static final class MessagesController {
        static final MessagesController[] accounts={new MessagesController(),new MessagesController()};
        static MessagesController getInstance(int slot) { return accounts[slot]; }
        final Map<Long,TLRPC.User> users=new HashMap<>();
        TLRPC.User getUser(long id) { return users.get(id); }
    }
    static final class ContactsController {
        static ContactsController getInstance(int slot) { return new ContactsController(); }
        final Map<Long,Boolean> contactsDict=Map.of(41L,true);
    }
    static final class SQLiteDatabase { final Set<String> members=new HashSet<>(); long ownedMembers; }
    static final class DatabaseUtils {
        static long longForQuery(SQLiteDatabase db,String sql,String[] args) {
            if (sql.contains("f.owner_id = ?")) {
                check(args.length == 1 && args[0].equals("11"));
                return db.ownedMembers;
            }
            check(sql.contains("folder_id = ? AND user_id = ?"));
            return db.members.contains(args[0]+":"+args[1]) ? 1 : 0;
        }
    }
    static final class WegramContactFolders {
        private static final String MEMBERS="contact_folder_members";
        private static final String FOLDERS="contact_folders";
        final int account; final long ownerId,session;
        static String decimal(long id) { return Long.toString(id); }
        /* STORE */
    }
    static final class FolderSearch {
        final WegramContactFolders folderStore; final int account=0;
        Map<Long,TLRPC.User> folderMembers;
        FolderSearch(WegramContactFolders store,Map<Long,TLRPC.User> members) {folderStore=store;folderMembers=members;}
        boolean isCurrent() { return folderStore.isActive(); }
        /* SEARCH */
    }
    public static void main(String[] args) {
        WegramContactFolders folders=WegramContactFolders.forAccount(0);
        check("x".repeat(100).equals(WegramContactFolders.normalizeName(" " + "x".repeat(100) + " ")));
        check(WegramContactFolders.normalizeName("x".repeat(101)) == null);
        check(WegramContactFolders.normalizeName("   ") == null);
        TLRPC.User contact=new TLRPC.User(41,true,false), noncontact=new TLRPC.User(42,false,false);
        TLRPC.User bot=new TLRPC.User(43,false,true), deleted=new TLRPC.User(44,false,false);
        TLRPC.User self=new TLRPC.User(11,false,false), flaggedSelf=new TLRPC.User(45,false,false);
        deleted.deleted=true; flaggedSelf.self=true;
        check(folders.canAssign(contact)&&folders.canAssign(noncontact)&&folders.canAssign(bot));
        check(!folders.canAssign(deleted)&&!folders.canAssign(self)&&!folders.canAssign(flaggedSelf)&&!folders.canAssign(null));
        check(folders.isMemberId(bot.id)&&!folders.isMemberId(11)&&!folders.isMemberId(0));
        check(!folders.isMemberId(0x4000000000000011L)&&!folders.isMemberId(0x2000000000000011L));
        Map<Long,TLRPC.User> known=MessagesController.getInstance(0).users;
        for(TLRPC.User user:List.of(contact,noncontact,bot,deleted,self,flaggedSelf)) known.put(user.id,user);
        SQLiteDatabase db=new SQLiteDatabase();
        db.members.add("9:44"); db.members.add("9:46");
        check(folders.canSaveNewMembers(db,0,List.of(41L,42L,43L)));
        check(!folders.canSaveNewMembers(db,0,List.of(44L))&&!folders.canSaveNewMembers(db,0,List.of(46L)));
        check(folders.canSaveNewMembers(db,9,List.of(43L,44L,46L))&&!folders.canSaveNewMembers(db,8,List.of(44L)));
        db.ownedMembers=WegramContactFolders.MAX_MEMBERS_PER_OWNER-1;
        check(folders.canGrowMembership(db,0,1) && !folders.canGrowMembership(db,0,2));
        db.ownedMembers=0;
        int maximum=WegramContactFolders.MAX_MEMBERS_PER_FOLDER;
        check(folders.canGrowMembership(db,0,maximum) && !folders.canGrowMembership(db,0,maximum+1));
        check(folders.canGrowMembership(db,maximum+2,maximum+1));
        FolderSearch search=new FolderSearch(folders,Map.of(contact.id,contact,bot.id,bot,noncontact.id,noncontact));
        check(search.canOpenDialog(43)&&search.canOpenUser(42)&&!search.canOpenDialog(44));
        bot.deleted=true;
        check(!search.canOpenUser(43)&&!search.canOpenDialog(43));
        search.folderMembers=null;
        check(search.canOpenDialog(41)&&!search.canOpenDialog(42));
        UserConfig.selectedAccount=1;
        check(!folders.isActive()&&WegramContactFolders.forAccount(0)==null&&WegramContactFolders.forAccount(1).ownerId==22);
        UserConfig.selectedAccount=0;
        UserConfig.accounts[0].session++;
        check(!folders.isActive()&&!search.canOpenDialog(41)&&WegramContactFolders.forAccount(0).isActive());
        System.out.println("PASS "+checks+" eligibility, stored member compatibility, search and owner/session assertions (host stubs)." );
    }
}
'''


if __name__ == "__main__":
    main()
