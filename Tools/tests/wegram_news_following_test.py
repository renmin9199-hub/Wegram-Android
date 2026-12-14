"""Exercise News Following cache isolation, display publication and split-album staging."""

import argparse
from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wegram_host_fixtures import java_sql_constants, java_string_literals


PROJECT = Path(__file__).resolve().parents[2]
SOURCES = PROJECT / "TMessagesProj/src/main/java/org/telegram"


def sql_with_post_order(expression, post_order):
    return post_order.join(
        java_string_literals(part) for part in re.split(r"\s*\+\s*POST_ORDER\s*\+\s*", expression)
    )


def verify_pruning(source, java_fixture):
    post_order = java_sql_constants(source, ("POST_ORDER",))["POST_ORDER"]
    db = sqlite3.connect(":memory:")
    for statement in re.findall(r'db\.execSQL\(("CREATE .*?)\);', source, re.S):
        db.execute(sql_with_post_order(statement, post_order))
    db.executemany(
        "INSERT INTO posts VALUES(?, 10, ?, 0, ?, 'subject', X'00', X'00')",
        [(owner, message, message) for owner in range(1, 9) for message in range(1, 301)]
        + [(1, message, message) for message in range(301, 651)],
    )
    prune = source.split("void prune(", 1)[1].split("int floor", 1)[0]
    statements = re.findall(r'db\.execSQL\((.+?), new Object\[\]', prune, re.S)
    assert len(statements) == 2
    age_trim, quota_trim = (sql_with_post_order(statement, post_order) for statement in statements)
    assert "new Object[]{owner, retainedPostCount(db, owner)}" in prune
    owner_limit = int(re.search(r"POSTS_PER_OWNER = (\d+);", source)[1])
    sizing = re.search(r'db\.rawQuery\(("SELECT length.*?)\+ POSTS_PER_OWNER,', source, re.S)[1]
    sizes = sql_with_post_order(sizing, post_order) + str(owner_limit)

    def trim(owner, cutoff):
        db.execute(age_trim, (owner, cutoff))
        lengths = ",".join(str(size) for size, in db.execute(sizes, (owner,)))
        result = subprocess.run([*java_fixture, str(owner), lengths], check=True, text=True, stdout=subprocess.PIPE)
        count = int(result.stdout.strip())
        db.execute(quota_trim, (owner, count))

    trim(1, 250)
    assert db.execute("SELECT MIN(message_id), MAX(message_id), COUNT(*) FROM posts WHERE owner_id=1").fetchone() == (
        351, 650, 300
    )
    assert db.execute(
        "SELECT owner_id, MIN(message_id), MAX(message_id), COUNT(*) FROM posts WHERE owner_id<>1 GROUP BY owner_id"
    ).fetchall() == [(owner, 1, 300, 300) for owner in range(2, 9)]
    trim(2, 250)
    assert db.execute("SELECT MIN(message_id), COUNT(*) FROM posts WHERE owner_id=2").fetchone() == (250, 51)
    assert db.execute("SELECT MIN(message_id), COUNT(*) FROM posts WHERE owner_id=3").fetchone() == (1, 300)
    db.executemany(
        "INSERT INTO posts VALUES(9, 10, ?, 0, ?, 'subject', ?, X'00')",
        [(message, message, bytes(65528)) for message in range(1, 101)],
    )
    trim(9, 0)
    assert db.execute("SELECT MIN(message_id), COUNT(*) FROM posts WHERE owner_id=9").fetchone() == (37, 64)
    assert db.execute("SELECT COUNT(*) FROM posts WHERE owner_id=3").fetchone() == (300,)
    db.close()
    print("PASS production SQLite trim: age and quota stay scoped to the current owner")


@contextmanager
def build_fixture(java, javac, store):
    source = (SOURCES / "messenger/WegramNewsFollowing.java").read_text(encoding="utf-8")
    constants = "\n".join(line for line in source.splitlines() if any(
        name in line and "=" in line and "static final" in line
        for name in ("PENDING_ALBUM_MILLIS", "MAX_PENDING_ALBUMS", "MAX_ALBUM_PARTS")
    ))
    types = source[source.index("    private static final class Candidate"):source.index("    private static final class Item")]
    methods = source[source.index("    private static void prunePendingAlbums"):source.index("    static boolean canDeliverAlert")]
    settings_types = source[source.index("    private static final class Session"):source.index("    private static final class Candidate")]
    display_types = source[source.index("    private static final class Item"):source.index("    static List<String> normalizeWords(")]
    refresh = source[source.index("    private static void refreshDisplayedPosts("):source.index("    private static void publish(")]
    get_posts = source[source.index("    public static List<MessageObject> getPosts("):source.index("    static void clearDeletedOwner(")]
    can_show = source[source.index("    private static boolean canShow("):source.index("    public static void load(")]
    persistence = (SOURCES / "messenger/WegramKeywordPersistence.java").read_text(encoding="utf-8")
    fence = persistence[persistence.index("    static final class ReadFence"):persistence.index("    private WegramKeywordPersistence()")]
    store_constants = "\n".join(re.findall(
        r"^    private static final .*?\b(?:POST_ORDER|POSTS_PER_OWNER|POST_BYTES_PER_OWNER) = .*?;$", store, re.M))
    quota = store[store.index("    private static int retainedPostCount("):store.index("    void clearOwner(")]
    harness = Path(__file__).with_name("WegramNewsFollowingAlbumFixture.java.in").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="wegram-news-test-") as temporary:
        path = Path(temporary) / "WegramNewsFollowingAlbumFixture.java"
        code = harness.replace("// PRODUCTION ALBUM STAGING", "\n".join((constants, types, methods)))
        code = code.replace("// PRODUCTION DISPLAY", "\n".join((settings_types, display_types, refresh, get_posts, can_show, fence)))
        path.write_text(code.replace("// PRODUCTION POST QUOTA", store_constants + "\n" + quota), encoding="utf-8")
        subprocess.run([javac, "-source", "17", "-target", "17", "-Xlint:-options", "-d", temporary, str(path)], check=True)
        yield [java, "-cp", temporary, path.stem]


def verify_navigation():
    main_tabs = (SOURCES / "ui/MainTabsActivity.java").read_text(encoding="utf-8")
    dialogs = (SOURCES / "ui/DialogsActivity.java").read_text(encoding="utf-8")
    channel = (SOURCES / "ui/ChatActivity.java").read_text(encoding="utf-8")
    backend = (SOURCES / "messenger/WegramNewsFollowing.java").read_text(encoding="utf-8")
    assert "newsTabShown = WegramNewsFollowing.canUseOfficialNews(currentAccount)" in main_tabs
    assert "setViewVisible(tabs[INDEX_CONTACTS], !newsTabShown" in main_tabs
    assert "if (!WegramNewsFollowing.canUseOfficialNews(currentAccount))" in dialogs
    channel_gate = re.search(r"private boolean isNewsChannel\(\)\s*\{([^}]+)\}", channel)
    assert channel_gate and "WegramNewsFollowing.canUseOfficialNews(currentAccount)" in channel_gate.group(1)
    assert "newsFeedAllowed()" not in channel_gate.group(1)
    assert "isPremium() && MessagesController.getInstance(account).newsFeedAllowed()" in backend
    print("PASS source wiring: Contacts retained for Following-only accounts and channel actions use the same News permission")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java", default="java", help="JDK 17 or newer executable")
    parser.add_argument("--javac", default="javac", help="JDK 17 or newer compiler")
    arguments = parser.parse_args()
    store = (SOURCES / "messenger/WegramNewsFollowingStore.java").read_text(encoding="utf-8")
    with build_fixture(arguments.java, arguments.javac, store) as fixture:
        verify_pruning(store, fixture)
        subprocess.run(fixture, check=True)
    verify_navigation()


if __name__ == "__main__":
    main()
