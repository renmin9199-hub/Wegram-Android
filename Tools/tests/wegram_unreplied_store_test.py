"""Run the production Unreplied SQL against synthetic private dialogs in SQLite."""

from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # Also supports embedded Windows Python.

from wegram_host_fixtures import FIRST_OWNER, MESSAGE_TIME, OTHER_PEER, SECOND_OWNER, SHARED_PEER, java_sql_constants


SOURCE = (Path(__file__).resolve().parents[2]
          / "TMessagesProj/src/main/java/org/telegram/messenger/WegramUnrepliedStore.java")
SQL_NAMES = (
    "CREATE_PEERS", "CREATE_PENDING_INDEX", "CREATE_INITIALIZED", "INSERT_PEER", "UPDATE_INCOMING",
    "UPDATE_RESOLVED", "UPDATE_SEEN", "RETRACT_INCOMING", "RECONCILE_PREVIOUS", "SELECT_PENDING",
    "SELECT_INITIALIZED", "INSERT_INITIALIZED",
)


def main():
    sql = java_sql_constants(SOURCE.read_text(encoding="utf-8"), SQL_NAMES)
    with sqlite3.connect(":memory:") as db:
        def run(name, *args):
            return db.execute(sql[name], args)

        def incoming(owner, peer, message, date):
            run("INSERT_PEER", owner, peer)
            run("UPDATE_INCOMING", message, date, owner, peer, message, message)

        def pending(owner):
            return run("SELECT_PENDING", owner).fetchall()

        for schema in ("CREATE_PEERS", "CREATE_PENDING_INDEX", "CREATE_INITIALIZED"):
            run(schema)
        run("INSERT_INITIALIZED", FIRST_OWNER)
        assert run("SELECT_INITIALIZED", FIRST_OWNER).fetchone() and not run("SELECT_INITIALIZED", SECOND_OWNER).fetchone()
        incoming(FIRST_OWNER, SHARED_PEER, 12, MESSAGE_TIME + 1)
        incoming(FIRST_OWNER, SHARED_PEER, 11, MESSAGE_TIME + 2)
        incoming(FIRST_OWNER, OTHER_PEER, 7, MESSAGE_TIME + 3)
        incoming(SECOND_OWNER, SHARED_PEER, 12, MESSAGE_TIME + 1)
        assert pending(FIRST_OWNER) == [(OTHER_PEER, 7, MESSAGE_TIME + 3), (SHARED_PEER, 12, MESSAGE_TIME + 1)]
        run("UPDATE_RESOLVED", 15, FIRST_OWNER, SHARED_PEER, 15)
        assert pending(FIRST_OWNER) == [(OTHER_PEER, 7, MESSAGE_TIME + 3)]
        assert pending(SECOND_OWNER) == [(SHARED_PEER, 12, MESSAGE_TIME + 1)]
        incoming(FIRST_OWNER, SHARED_PEER, 14, MESSAGE_TIME + 4)
        incoming(FIRST_OWNER, SHARED_PEER, 17, MESSAGE_TIME + 5)
        # A new message arrives after the "no reply needed" confirmation snapshot.
        run("UPDATE_SEEN", 12, FIRST_OWNER, SHARED_PEER, 12, 12)
        run("UPDATE_SEEN", 7, FIRST_OWNER, OTHER_PEER, 7, 7)
        assert pending(FIRST_OWNER) == [(SHARED_PEER, 17, MESSAGE_TIME + 5)]
        # A delayed retraction targeting an older message may not remove the current one.
        run("RETRACT_INCOMING", 14, 14, FIRST_OWNER, SHARED_PEER, 14)
        assert pending(FIRST_OWNER) == [(SHARED_PEER, 17, MESSAGE_TIME + 5)]
        run("RETRACT_INCOMING", 17, 17, FIRST_OWNER, SHARED_PEER, 17)
        assert pending(FIRST_OWNER) == []
        incoming(FIRST_OWNER, SHARED_PEER, 17, MESSAGE_TIME + 6)
        assert pending(FIRST_OWNER) == []
        run("RECONCILE_PREVIOUS", 16, MESSAGE_TIME + 4, FIRST_OWNER, SHARED_PEER, 17, 16)
        assert pending(FIRST_OWNER) == [(SHARED_PEER, 16, MESSAGE_TIME + 4)]
        db.commit()
        incoming(FIRST_OWNER, SHARED_PEER, 19, MESSAGE_TIME + 7)
        db.rollback()
        assert pending(FIRST_OWNER) == [(SHARED_PEER, 16, MESSAGE_TIME + 4)]
        assert pending(SECOND_OWNER) == [(SHARED_PEER, 12, MESSAGE_TIME + 1)]
    print("PASS production Unreplied SQL: ordering, manual reply and no-reply watermarks, retraction, owner isolation and rollback")


if __name__ == "__main__":
    main()
