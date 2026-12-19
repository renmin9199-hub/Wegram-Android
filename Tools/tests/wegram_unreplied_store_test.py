"""Run the production Unreplied SQL against synthetic private dialogs in SQLite."""

from pathlib import Path
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))  # Also supports embedded Windows Python.

from wegram_host_fixtures import FIRST_OWNER, MESSAGE_TIME, OTHER_PEER, SECOND_OWNER, SHARED_PEER, java_sql_constants


SOURCE = (Path(__file__).resolve().parents[2]
          / "TMessagesProj/src/main/java/org/telegram/messenger/WegramUnrepliedStore.java")
SQL_NAMES = (
    "CREATE_PEERS", "CREATE_PENDING_INDEX", "CREATE_INITIALIZED", "INSERT_PEER", "UPDATE_INCOMING",
    "UPDATE_RESOLVED", "UPDATE_SEEN", "RETRACT_INCOMING", "RECONCILE_PREVIOUS", "SELECT_PENDING",
    "SELECT_INITIALIZED", "INSERT_INITIALIZED", "CREATE_OUTGOING", "INSERT_OUTGOING", "SELECT_OUTGOING",
    "PRUNE_OUTGOING", "DELETE_OUTGOING", "ADD_BLOCK_DATE", "DISMISS_BLOCKED",
)


def test_block_migration(sql):
    # Use the pre-v3 layout, including pending and manually dismissed peers.
    legacy = sql["CREATE_PEERS"].replace("blocked_before INTEGER NOT NULL DEFAULT 0, ", "")
    assert "blocked_before" not in legacy
    for version in (1, 2):
        with sqlite3.connect(":memory:") as db:
            db.execute(legacy)
            db.execute(sql["CREATE_PENDING_INDEX"])
            db.execute(sql["CREATE_INITIALIZED"])
            if version == 2:
                db.execute(sql["CREATE_OUTGOING"])
            for owner in (FIRST_OWNER, SECOND_OWNER):
                db.execute("INSERT INTO unreplied_peer (owner_id,peer_id,incoming_id,incoming_date) VALUES (?,?,?,?)",
                           (owner, SHARED_PEER, 20, MESSAGE_TIME))
            if version == 1:
                db.execute(sql["CREATE_OUTGOING"])
            db.execute(sql["ADD_BLOCK_DATE"])
            db.execute(sql["DISMISS_BLOCKED"], (22, MESSAGE_TIME + 5, FIRST_OWNER, SHARED_PEER))
            def pending(owner):
                return db.execute(sql["SELECT_PENDING"], (owner,)).fetchall()
            assert not pending(FIRST_OWNER) and pending(SECOND_OWNER) == [(SHARED_PEER, 20, MESSAGE_TIME)]
            for mid, delta in ((22, 5), (23, 2), (24, 5)):
                db.execute(sql["UPDATE_INCOMING"], (mid, MESSAGE_TIME + delta, FIRST_OWNER, SHARED_PEER, mid, mid))
                assert bool(pending(FIRST_OWNER)) == (mid == 24)
            db.execute(sql["DISMISS_BLOCKED"], (0, 0, FIRST_OWNER, SHARED_PEER))
            assert not pending(FIRST_OWNER)


def test_outgoing_recovery(sql):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "unreplied.sqlite"
        with sqlite3.connect(path) as original:
            for schema in ("CREATE_PEERS", "CREATE_PENDING_INDEX", "CREATE_INITIALIZED"):
                original.execute(sql[schema])
            for owner in (FIRST_OWNER, SECOND_OWNER):
                original.execute(sql["INSERT_PEER"], (owner, SHARED_PEER))
                original.execute(sql["UPDATE_INCOMING"], (10, MESSAGE_TIME, owner, SHARED_PEER, 10, 10))
        original.close()

        # Reopen the database with the outgoing journal, then save the initialization marker.
        with sqlite3.connect(path) as upgraded:
            upgraded.execute(sql["CREATE_OUTGOING"])
            upgraded.execute(sql["INSERT_INITIALIZED"], (FIRST_OWNER,))
            for owner, message in ((FIRST_OWNER, 11), (FIRST_OWNER, 12), (FIRST_OWNER, 13), (SECOND_OWNER, 13)):
                upgraded.execute(sql["INSERT_OUTGOING"], (owner, message, SHARED_PEER))
            upgraded.execute(sql["PRUNE_OUTGOING"], (FIRST_OWNER, FIRST_OWNER, 2))
        upgraded.close()

        with sqlite3.connect(path) as restarted:
            def recover(owner):
                return restarted.execute(sql["SELECT_OUTGOING"], (owner, owner)).fetchall()

            assert restarted.execute(sql["SELECT_INITIALIZED"], (FIRST_OWNER,)).fetchone()
            assert recover(FIRST_OWNER) == [(13, SHARED_PEER), (12, SHARED_PEER)]
            assert recover(SECOND_OWNER) == [(13, SHARED_PEER)]
            restarted.execute(sql["DELETE_OUTGOING"], (FIRST_OWNER, 13))
            assert recover(FIRST_OWNER) == [(12, SHARED_PEER)] and recover(SECOND_OWNER) == [(13, SHARED_PEER)]
            restarted.execute(sql["UPDATE_RESOLVED"], (12, FIRST_OWNER, SHARED_PEER, 12))
            assert not recover(FIRST_OWNER)
            restarted.execute(sql["UPDATE_INCOMING"], (14, MESSAGE_TIME + 1, SECOND_OWNER, SHARED_PEER, 14, 14))
            assert not recover(SECOND_OWNER)
            restarted.execute(sql["UPDATE_INCOMING"], (20, MESSAGE_TIME + 2, FIRST_OWNER, SHARED_PEER, 20, 20))
            for i in range(20):
                peer = 94000 + i
                restarted.execute(sql["INSERT_PEER"], (FIRST_OWNER, peer))
                restarted.execute(sql["UPDATE_INCOMING"], (20, MESSAGE_TIME, FIRST_OWNER, peer, 20, 20))
                restarted.execute(sql["INSERT_OUTGOING"], (FIRST_OWNER, 100+i, peer))
            for mid in range(200,392):
                restarted.execute(sql["INSERT_OUTGOING"], (FIRST_OWNER, mid, SHARED_PEER))
            restarted.execute(sql["PRUNE_OUTGOING"], (FIRST_OWNER, FIRST_OWNER, 192))
        restarted.close()
        with sqlite3.connect(path) as restarted:
            rows = recover(FIRST_OWNER)
            assert rows[:2] == [(391, SHARED_PEER), (390, SHARED_PEER)]
            assert len(rows) == 22 and len(set(peer for _,peer in rows)) == 21
            assert not recover(SECOND_OWNER)
        restarted.close()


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
    test_block_migration(sql)
    test_outgoing_recovery(sql)
    print("PASS production Unreplied SQL: watermarks, retraction, rollback, owner isolation and bounded outgoing restart recovery")


if __name__ == "__main__":
    main()
