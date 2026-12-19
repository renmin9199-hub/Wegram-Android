#!/usr/bin/env python3
"""Test the production private-chat ledger on the JVM with an isolated, reopenable SQLite file."""

import argparse
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile


HARNESS = r"""
package org.telegram.messenger;

import java.util.*;
import java.util.concurrent.atomic.AtomicLong;
import org.telegram.messenger.WegramMassSpamLedger.Row;

final class LedgerTest {
    static final int NOW = 1_800_000_000, DAY = 86400;
    static final String AD = "text:synthetic private ad", TARGET = "target:host/path?promo=qa";
    static final long OWNER = 8000000007L, PEER = 7300000111L;

    static final class InjectedFailure extends RuntimeException {}
    static class Bridge implements WegramMassSpamLedger.Db {
        private final Scanner in = new Scanner(System.in);
        int failOnJob;
        public void exec(String sql, Object... args) { rows(sql, args); }
        public List<String[]> rows(String sql, Object... args) {
            if (sql.startsWith("INSERT OR IGNORE INTO j_") && failOnJob > 0 && --failOnJob == 0) {
                throw new InjectedFailure();
            }
            StringBuilder query = new StringBuilder(sql);
            for (Object value : args) query.append('\t').append(
                value == null ? "N" : (value instanceof Number ? "I" : "S") + value);
            System.out.println(query);
            List<String[]> result = new ArrayList<>();
            for (String line; !(line = in.nextLine()).equals(".");) {
                if (line.equals("ERROR")) throw new AssertionError(sql);
                String[] row = line.split("\t", -1);
                for (int c=0; c<row.length; ++c) row[c] = row[c].equals("N") ? null : row[c].substring(1);
                result.add(row);
            }
            return result;
        }
        public void transaction(Runnable work) {
            exec("BEGIN");
            try {
                work.run();
                exec("COMMIT");
            } catch (RuntimeException | Error error) {
                exec("ROLLBACK");
                throw error;
            }
        }
    }

    final Bridge db = new Bridge();
    static class Coordinator {
        static int opened, closed;
        static boolean failInit;
        static java.io.File file() { return new java.io.File("."); }
        static class Database extends Bridge {
            final Database db=this;
            Database(java.io.File file) { opened++; }
            public void close() { closed++; }
            public void exec(String sql, Object... args) {
                if (failInit) throw new InjectedFailure();
                super.exec(sql,args);
            }
        }
        static class Background {}
        static class UserConfig {
            static final int MAX_ACCOUNT_COUNT=30;
            static int[] getActivatedAccounts(){return new int[]{0,1,18,29};}
            static void getAccountForDisplay(int a){if(a==18)throw new InjectedFailure();}
            static UserConfig getInstance(int a){return new UserConfig(a);}
            final int slot;
            UserConfig(int slot) {this.slot=slot;}
            String getNotificationSessionId(){return slot==0?"login-A":"login-D";}
        }
        static class Snapshot {
            final long owner, massSpamGeneration=1;
            Snapshot(long owner){this.owner=owner;}
            boolean massSpamActive(){return true;}
        }
        static Snapshot policy(int a){return a==1?null:new Snapshot(a==0?OWNER:OWNER+3);}
        /* COORDINATOR */
        static void test() {
            failInit=true;
            assert !clearDeletedOwner(OWNER);
            assert ledger==null && database==null && opened==1 && closed==1;
            failInit=false;
            open();
            assert accounts.size()==2 && scopes[0]!=null && scopes[29]!=null;
            assert scopes[1]==null && scopes[18]==null && ledger.members().size()==4;
            assert clearDeletedOwner(OWNER) && scopes[0]==null;
            assert accounts.size()==1 && accounts.get(scopes[29])==29 && ledger.members().size()==3;
            reset();
            reset();
            assert opened==closed && opened==2 && accounts.isEmpty() && scopes[29]==null;
        }
    }
    WegramMassSpamLedger ledger = new WegramMassSpamLedger(db);
    String a, b, c, d;
    void reset() {
        for (String[] member : ledger.members()) ledger.retire(member[0]);
        a = ledger.enroll(0, OWNER, "login-A", 1);
        b = ledger.enroll(1, OWNER+1, "login-B", 1);
        c = ledger.enroll(18, OWNER+2, "login-C", 1);
        d = ledger.enroll(29, OWNER+3, "login-D", 1);
    }
    Row remember(String recipient, long peer, int mid, int time, String... keys) {
        return ledger.remember(recipient, peer, mid, time, 0, ledger.fingerprints(List.of(keys)), Set.of(42), time);
    }
    Set<String> promote(Row row, int now) { return ledger.promote(row, ledger.lookup(row, now), now); }
    Row receive(String recipient, long peer, int mid, int now, String... keys) {
        Row row = remember(recipient,peer,mid,now,keys);
        if (row != null) promote(row,now);
        return row;
    }
    List<Row> jobs(String recipient) {
        List<Row> result = new ArrayList<>();
        for (Row job=ledger.next(recipient,0); job!=null; job=ledger.next(recipient,job.seq)) {
            assert result.size() < 100 : "job cursor stalled";
            result.add(job);
        }
        return result;
    }
    void reconnect() {
        db.exec("@reopen");
        ledger = new WegramMassSpamLedger(db);
    }

    void fourSendersAndRestart() {
        reset();
        Row first = receive(a,PEER,1,NOW,AD,TARGET);
        assert first.ref.equals(receive(a,PEER,1,NOW,AD,TARGET).ref);
        receive(a,PEER,2,NOW,AD,TARGET);
        receive(a,PEER+1,3,NOW,AD,TARGET);
        receive(a,PEER+2,4,NOW,AD,TARGET);
        assert jobs(a).isEmpty();
        reconnect();
        assert a.equals(ledger.enroll(0, OWNER, "login-A", 1));
        Row fourth = remember(a,PEER+3,5,NOW,AD,TARGET,"target:unrelated");
        db.failOnJob = 2;
        try {
            promote(fourth,NOW);
            throw new AssertionError("expected queue transaction failure");
        } catch (InjectedFailure expected) {}
        assert jobs(a).isEmpty() && db.rows("SELECT * FROM rules").isEmpty();
        reconnect();
        assert promote(fourth,NOW).equals(Set.of(a));
        assert jobs(a).size()==5 && jobs(b).isEmpty();
        Row job = ledger.next(a,0);
        assert !job.joint && job.keys.size()==2 && job.proof.equals(Set.of(42));
        assert ledger.dialog(job).size()==2 : "distinct direct hits, not duplicate jobs per fingerprint";
        assert job.ref.equals(first.ref);
        ledger.discard(job);
        reconnect();
        assert jobs(a).size()==4 && !ledger.pending(first);
        assert !ledger.pending(receive(a,PEER+4,6,NOW+1,"target:unrelated"));
        assert ledger.pending(receive(a,PEER+4,7,NOW+1,TARGET));
        assert ledger.pending(receive(a,PEER+5,8,NOW+2,AD));
        assert !ledger.pending(receive(b,PEER+6,9,NOW+2,AD));
        ledger.removed(a,PEER+1,List.of(4)); // Wrong sender.
        assert jobs(a).size()==6;
        ledger.removed(a,0,List.of(4));
        ledger.removed(a,PEER+3,null);
        assert jobs(a).size()==4;
    }

    void jointAndRetirement() {
        reset();
        for (String s : List.of(a,b,c,d)) receive(s,PEER,88,NOW,TARGET);
        for (String s : List.of(a,b,c,d)) assert jobs(s).isEmpty() : "one sender is one vote";
        receive(a,PEER+1,89,NOW,"text:other",TARGET);
        receive(b,PEER+2,99,NOW,"text:variant",TARGET);
        assert jobs(a).isEmpty() && jobs(b).isEmpty();
        receive(d,PEER+3,90,NOW,TARGET);
        assert jobs(a).size()==2 && jobs(b).size()==2 && jobs(c).size()==1 && jobs(d).size()==2;
        assert ledger.next(a,0).joint && ledger.next(a,0).target;
        ledger.retire(ledger.slot(18)); // Removes a redundant vote only.
        assert jobs(a).size()==2;
        ledger.retire(ledger.slot(29)); // Fourth sender lost.
        assert jobs(a).isEmpty() && jobs(b).isEmpty();
        String other = ledger.enroll(1,OWNER+9,"replacement",1);
        assert !other.equals(b) && jobs(other).isEmpty();
        assert db.rows("SELECT ref FROM evidence WHERE scope=?",b).isEmpty();
        receive(a,PEER+2,91,NOW,TARGET);
        assert jobs(a).isEmpty();
        receive(a,PEER+3,92,NOW,TARGET);
        assert jobs(a).size()==4;
        ledger.retire(ledger.slot(1));
        assert jobs(a).size()==4;
        ledger.enroll(0,OWNER,"login-A",2); // Disable and then enable again.
        assert jobs(a).isEmpty() && db.rows("SELECT ref FROM evidence WHERE scope=?",a).isEmpty();
        receive(a,PEER,1,NOW,TARGET);
        ledger.enroll(0,OWNER,"new-login",2);
        assert jobs(a).isEmpty() && db.rows("SELECT ref FROM evidence WHERE scope=?",a).isEmpty();
    }

    void editWithdrawalAndDelayedVerification() {
        reset();
        Row old = receive(a,PEER,11,NOW,AD);
        receive(a,PEER+1,12,NOW,AD);
        receive(a,PEER+2,13,NOW,AD);
        Row seed = remember(a,PEER+3,14,NOW,AD);
        List<Row> candidates = ledger.lookup(seed,NOW);
        assert candidates.size()==4;
        List<Row> checked = new ArrayList<>(candidates);
        checked.removeIf(r -> r.peer==PEER);
        assert ledger.promote(seed,checked,NOW).isEmpty() : "recipient protection removed one vote";
        Row edit = ledger.remember(a,PEER,11,NOW+60,1,ledger.fingerprints(List.of(TARGET)),null,NOW+60);
        assert edit.date==NOW && edit.proof==null && !edit.ref.equals(old.ref);
        assert ledger.promote(seed,candidates,NOW+60).isEmpty() : "edit invalidated cached lookup";
        assert remember(a,PEER,11,NOW+100,AD)==null : "older edit must not replace newer evidence";
        ledger.removed(a,0,List.of(12));
        receive(a,PEER+4,15,NOW+60,AD);
        assert jobs(a).isEmpty();
        receive(a,PEER+5,16,NOW+60,AD);
        assert jobs(a).size()==4 && !ledger.pending(edit);
        ledger.remember(a,PEER+5,16,NOW,2,Set.of(),null,NOW+75);
        assert jobs(a).size()==3 : "edit to non-matching text removes only its own work";
    }

    void boundariesAndCapacity() {
        reset();
        receive(a,PEER,1,NOW-DAY,AD);
        for (int i=2;i<=4;i++) receive(a,PEER+i,i,NOW,AD);
        assert jobs(a).isEmpty();
        receive(a,PEER+5,5,NOW,AD);
        assert jobs(a).size()==4;
        for (int i=1;i<=WegramMassSpamLedger.LIMIT+3;i++) receive(a,PEER+6,100+i,NOW,"text:other"+i);
        assert jobs(a).size()==4;
        assert db.rows("SELECT ref FROM m_"+a).size()==4+WegramMassSpamLedger.LIMIT;
        assert ledger.pending(receive(a,PEER+7,6,NOW+7*DAY-1,AD));
        assert !ledger.pending(receive(a,PEER+8,7,NOW+7*DAY,AD)) : "rule must not slide";
        assert jobs(a).size()==5 : "expiry does not discard unexecuted jobs";
        reconnect();
        Row pending = ledger.next(a,0);
        ledger.remember(a,pending.peer,pending.mid,pending.date,pending.edit,
                ledger.fingerprints(List.of(AD)),pending.proof,NOW+7*DAY+1);
        assert ledger.pending(pending) : "late inbox replay may not erase an outstanding job";
    }

    void ownerSpecificProtection() {
        reset();
        for (String recipient : List.of(a,b)) {
            receive(recipient,PEER,401,NOW,AD);
            receive(recipient,PEER+1,402,NOW,AD);
        }
        assert jobs(a).isEmpty() && jobs(b).isEmpty() : "two senders x two recipients is not four";
        receive(a,PEER+2,403,NOW,AD);
        Row fourth=remember(b,PEER+3,404,NOW,AD);
        List<Row> checked=ledger.lookup(fourth,NOW);
        assert checked.size()==6;
        // Same sender, same message number. B's whitelist or manual reply applies only on B.
        checked.removeIf(r -> r.scope.equals(b) && r.peer==PEER);
        ledger.promote(fourth,checked,NOW);
        assert jobs(a).size()==3 && jobs(b).size()==2;
        assert ledger.next(a,0).peer==PEER && ledger.next(b,0).peer==PEER+1;
        reset();
        receive(a,PEER,411,NOW,TARGET);
        receive(a,PEER+1,412,NOW,TARGET);
        receive(b,PEER+2,413,NOW,TARGET);
        fourth=remember(b,PEER+3,414,NOW,TARGET);
        checked=ledger.lookup(fourth,NOW);
        checked.removeIf(r -> r.peer==PEER+2);
        assert ledger.promote(fourth,checked,NOW).isEmpty() : "protected sender cannot be a fourth vote";
        assert jobs(a).isEmpty() && jobs(b).isEmpty();
        ledger.promote(fourth,ledger.lookup(fourth,NOW),NOW);
        assert jobs(a).size()==2 && jobs(b).size()==2 : "2+2 independent strangers";
    }

    void deferredFourth() {
        reset();
        for (int i=0; i<3; i++) receive(a,PEER+i,100+i,NOW,AD);
        assert ledger.resume(a,NOW).isEmpty();
        Row fourth=ledger.remember(b,PEER+3,103,NOW,0,ledger.fingerprints(List.of(AD)),null,NOW);
        ledger.promote(fourth,List.of(fourth),NOW);
        assert jobs(a).isEmpty() && jobs(b).isEmpty();
        Row seed=ledger.resume(a,NOW+1).get(0);
        ledger.promote(seed,ledger.lookup(seed,NOW+1),NOW+1);
        assert jobs(a).size()==3 && jobs(b).size()==1;
        assert ledger.resume(a,NOW+2).isEmpty();
    }

    void independentAfterJoint() {
        reset();
        for (int i=0; i<3; i++) receive(a,PEER+i,100+i,NOW,AD);
        receive(b,PEER+3,103,NOW,AD);
        assert jobs(a).size()==3 && jobs(b).size()==1;
        receive(a,PEER+4,104,NOW+1,AD);
        assert jobs(a).size()==4;
        ledger.retire(ledger.slot(1));
        assert jobs(a).size()==4 && !ledger.next(a,0).joint : "four valid local senders survive a joint withdrawal";
    }

    void confirmedDeletion() {
        reset();
        for (int i=0; i < 4; i++) receive(i == 0 ? a : b, PEER+i, 50+i, NOW, AD);
        for (int i=0; i < 4; i++) receive(c, PEER+50+i, 70+i, NOW, TARGET);
        assert jobs(a).size()==1 && jobs(b).size()==3 && jobs(c).size()==4;
        reconnect();
        ledger.clearDeletedOwner(OWNER);
        assert ledger.members().size()==3;
        assert db.rows("SELECT name FROM sqlite_master WHERE name IN (?,?)","m_"+a,"j_"+a).isEmpty();
        for (String table : List.of("evidence", "members", "sources")) {
            assert db.rows("SELECT 1 FROM "+table+" WHERE scope=?",a).isEmpty();
        }
        assert jobs(b).isEmpty() && jobs(c).size()==4 : "invalidate dependent joint rule only";
        String replacement=ledger.enroll(0,OWNER+10,"replacement-login",1);
        receive(replacement,PEER,90,NOW,AD);
        ledger.clearDeletedOwner(OWNER);
        assert db.rows("SELECT 1 FROM m_"+replacement).size()==1 : "retry must not clear a reused slot";
        assert jobs(c).size()==4;
    }

    void anonymity() {
        reset();
        for (int i=0;i<4;i++) receive(i==0 ? a:b,PEER+i,i+1,NOW,AD,TARGET);
        for (String table : List.of("members","sources","rules","evidence")) {
            for (String[] tuple : db.rows("SELECT * FROM "+table)) for (String value : tuple) {
                assert !value.contains(AD) && !value.contains(TARGET) && !value.contains("login-");
                assert !value.equals(""+PEER) && !value.equals(""+OWNER);
            }
        }
        for (String[] tuple : db.rows("SELECT k,scope,who,ref FROM evidence")) {
            assert tuple[0].matches("[pt][0-9a-f]{64}");
            for (int i=1;i<4;i++) assert tuple[i].matches("[0-9a-f]{64}");
        }
        Set<String> first = ledger.fingerprints(List.of(AD,TARGET));
        reconnect();
        assert first.equals(ledger.fingerprints(List.of(AD,TARGET)));
        db.exec("@new");
        assert Collections.disjoint(first,new WegramMassSpamLedger(db).fingerprints(List.of(AD,TARGET)));
    }

    public static void main(String[] args) {
        LedgerTest t = new LedgerTest();
        t.fourSendersAndRestart();
        t.jointAndRetirement();
        t.editWithdrawalAndDelayedVerification();
        t.boundariesAndCapacity();
        t.ownerSpecificProtection();
        t.deferredFourth();
        t.independentAfterJoint();
        t.confirmedDeletion();
        t.reset();
        Coordinator.test();
        t.anonymity();
    }
}
"""


def bridge(process, path):
    """A line protocol for synthetic printable fixture values. Keep integer binds and NULL distinct."""
    db = sqlite3.connect(path, isolation_level=None)
    try:
        for request in process.stdout:
            sql, *raw = request.rstrip("\r\n").split("\t")
            try:
                if sql in ("@reopen", "@new"):
                    db.close()
                    db = sqlite3.connect(path if sql == "@reopen" else ":memory:", isolation_level=None)
                else:
                    values = [None if v == "N" else int(v[1:]) if v.startswith("I") else v[1:] for v in raw]
                    for row in db.execute(sql, values):
                        print(*["N" if v is None else "S" + str(v) for v in row], sep="\t", file=process.stdin)
                print(".", file=process.stdin, flush=True)
            except sqlite3.Error:
                print("ERROR", file=process.stdin, flush=True)
                raise
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()
    src = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram/messenger/WegramMassSpamLedger.java"
    with tempfile.TemporaryDirectory(prefix="wegram-qa-ledger-") as name:
        out = Path(name)
        ledger = out / src.name
        java, count = re.subn(r"\bLIMIT = 2000\b", "LIMIT = 12", src.read_text(encoding="utf-8"))
        assert count == 1, "review the production candidate cap"
        ledger.write_text(java, encoding="utf-8")
        harness = out / "LedgerTest.java"
        driver = (src.parent / "WegramMassSpam.java").read_text(encoding="utf-8")
        fields = driver[driver.index("private static WegramMassSpamLedger ledger;"):driver.index("static long version()")]
        methods = driver[driver.index("private static void reset()"):driver.index("static void retired(")]
        harness.write_text(HARNESS.replace("/* COORDINATOR */", fields + methods), encoding="utf-8")
        subprocess.run([args.jdk / "bin/javac", "-encoding", "UTF-8", "-d", out, ledger, harness], check=True)
        with subprocess.Popen([args.jdk / "bin/java", "-ea", "-cp", out, "org.telegram.messenger.LedgerTest"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
            bridge(proc, out / "private.db")
            if proc.wait():
                raise SystemExit(proc.returncode)
    print("PASS ledger sender dedup, rollback, replay, expiry, withdrawal, edits, capacity, anonymity, per-slot isolation, close and owner deletion")


if __name__ == "__main__":
    main()
