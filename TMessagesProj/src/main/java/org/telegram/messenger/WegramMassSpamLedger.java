package org.telegram.messenger;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.ArrayList;

import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/**
 * One transaction boundary for the anonymised index and all recipients of a match.
 * Only the recipient's private m_ and j_ tables resolve a reference or contain work.
 * Confined to globalQueue. The database is excluded from backup.
 */
final class WegramMassSpamLedger {
    static final int WINDOW = 86400, LIFE = 7 * WINDOW, LIMIT = 2000;
    interface Db {
        void exec(String sql, Object... args);
        List<String[]> rows(String sql, Object... args);
        void transaction(Runnable run);
    }
    private final Db db;
    private final Mac mac;

    WegramMassSpamLedger(Db db) {
        this.db = db;
        db.exec("CREATE TABLE IF NOT EXISTS installation (id INTEGER PRIMARY KEY, secret TEXT NOT NULL)");
        if (db.rows("SELECT id FROM installation").isEmpty()) {
            byte[] random = new byte[32];
            new SecureRandom().nextBytes(random);
            db.exec("INSERT OR IGNORE INTO installation VALUES(1,?)", hex(random));
        }
        try {
            mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(db.rows("SELECT secret FROM installation WHERE id=1").get(0)[0]
                    .getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException(e);
        }
        db.exec("CREATE TABLE IF NOT EXISTS members(slot TEXT PRIMARY KEY, scope TEXT UNIQUE, epoch TEXT)");
        db.exec("CREATE TABLE IF NOT EXISTS evidence(k TEXT,scope TEXT,who TEXT,ref TEXT,stamp INTEGER,PRIMARY KEY(k,ref))");
        db.exec("CREATE INDEX IF NOT EXISTS ev_ref ON evidence(scope,ref)");
        db.exec("CREATE INDEX IF NOT EXISTS ev_time ON evidence(stamp)");
        db.exec("CREATE TABLE IF NOT EXISTS rules(id INTEGER PRIMARY KEY AUTOINCREMENT,k TEXT,local TEXT,started INTEGER)");
        db.exec("CREATE INDEX IF NOT EXISTS rule_key ON rules(k,started)");
        db.exec("CREATE TABLE IF NOT EXISTS sources(rule INTEGER,scope TEXT,who TEXT,PRIMARY KEY(rule,scope,who))");
    }

    private static String hex(byte[] data) {
        char[] out = new char[data.length * 2];
        String digits = "0123456789abcdef";
        for (int i = 0; i < data.length; i++) {
            out[2*i] = digits.charAt((data[i] >>> 4) & 15);
            out[2*i+1] = digits.charAt(data[i] & 15);
        }
        return new String(out);
    }

    private String hash(String value) {
        return hex(mac.doFinal(value.getBytes(StandardCharsets.UTF_8)));
    }

    String slot(int account) { return hash("slot:" + account); }
    String scope(long owner) { return hash("recipient:" + owner); }
    private String who(long peer) { return hash("sender:" + peer); }

    Set<String> fingerprints(List<String> keys) {
        Set<String> result = new LinkedHashSet<>();
        for (String key : keys) result.add((key.startsWith("target:") ? "p" : "t") + hash("content:" + key));
        return result;
    }

    List<String[]> members() {
        return db.rows("SELECT slot,scope,epoch FROM members");
    }

    private static String checked(String scope) {
        if (scope == null || !scope.matches("[0-9a-f]{64}")) throw new IllegalArgumentException();
        return scope;
    }

    String enroll(int account, long owner, String session, long generation) {
        String slot = slot(account), s = scope(owner), epoch = hash("login:" + s + ":" + session + ":" + generation);
        db.transaction(() -> {
            for (String[] row : db.rows("SELECT slot,scope,epoch FROM members WHERE slot=? OR scope=?", slot, s)) {
                if (slot.equals(row[0]) && s.equals(row[1]) && epoch.equals(row[2])) return;
                withdraw(checked(row[1]));
            }
            db.exec("CREATE TABLE m_" + s + "(seq INTEGER PRIMARY KEY AUTOINCREMENT,ref TEXT UNIQUE,peer INTEGER,mid INTEGER,"
                    + "stamp INTEGER,edit INTEGER,proof TEXT,UNIQUE(peer,mid))");
            db.exec("CREATE INDEX mid_" + s + " ON m_" + s + "(mid)");
            db.exec("CREATE TABLE j_" + s + "(ref TEXT,rule INTEGER,PRIMARY KEY(ref,rule))");
            db.exec("INSERT INTO members VALUES(?,?,?)", slot,s,epoch);
        });
        return s;
    }

    void retire(String slot) {
        db.transaction(() -> {
            for (String[] row : db.rows("SELECT scope FROM members WHERE slot=?", slot)) withdraw(checked(row[0]));
        });
    }

    // A confirmed deletion can be retried after the slot has been reused.
    void clearDeletedOwner(long owner) {
        String s = scope(owner);
        db.transaction(() -> withdraw(s));
    }

    private void withdraw(String s) {
        db.exec("DELETE FROM members WHERE scope=?", s);
        db.exec("DELETE FROM evidence WHERE scope=?", s);
        db.exec("DROP TABLE IF EXISTS j_" + s);
        db.exec("DROP TABLE IF EXISTS m_" + s);
        db.exec("DELETE FROM sources WHERE scope=?", s);
        db.exec("DELETE FROM rules WHERE local=? OR (local='' AND "
                + "(SELECT count(DISTINCT who) FROM sources WHERE rule=rules.id) < 4)", s);
        db.exec("DELETE FROM sources WHERE rule NOT IN (SELECT id FROM rules)");
        for (String[] row : members()) db.exec("DELETE FROM j_" + checked(row[1]) + " WHERE rule NOT IN (SELECT id FROM rules)");
    }

    static final class Row {
        final String scope, ref;
        final long seq, peer;
        final int mid, date, edit;
        final Set<Integer> proof;
        final Set<String> keys = new LinkedHashSet<>();
        boolean joint, target;
        Row(String scope, String[] r) {
            this.scope = scope;
            seq = Long.parseLong(r[0]);
            ref = r[1];
            peer = Long.parseLong(r[2]);
            mid = Integer.parseInt(r[3]);
            date = Integer.parseInt(r[4]);
            edit = Integer.parseInt(r[5]);
            proof = r[6] == null ? null : new HashSet<>();
            if (proof != null && !r[6].isEmpty()) for (String id : r[6].split(",")) proof.add(Integer.parseInt(id));
        }
    }

    private void erase(String s, String where, Object... args) {
        String refs = "(SELECT ref FROM m_" + s + " WHERE " + where + ")";
        db.exec("DELETE FROM evidence WHERE scope='" + s + "' AND ref IN " + refs, args);
        db.exec("DELETE FROM j_" + s + " WHERE ref IN " + refs, args);
        db.exec("DELETE FROM m_" + s + " WHERE " + where, args);
    }

    void removed(String s, long peer, List<Integer> ids) {
        db.transaction(() -> {
            if (ids == null) {
                if (peer > 0) erase(s, "peer=?", peer);
            } else {
                for (int i = 0; i < ids.size(); i += 400) {
                    List<Integer> part = ids.subList(i, Math.min(ids.size(), i + 400));
                    String marks = marks(part.size());
                    erase(s, (peer > 0 ? "peer=" + peer + " AND " : "") + "mid IN (" + marks + ")", part.toArray());
                }
            }
        });
    }

    void discard(Row row) {
        db.transaction(() -> erase(row.scope, "ref=?", row.ref));
    }

    private void expire(int now) {
        db.exec("DELETE FROM evidence WHERE stamp<=?", now - WINDOW);
        // An expired rule cannot accept new messages. Keep its provenance while old work is outstanding.
        if (db.rows("SELECT 1 FROM rules WHERE started<=? LIMIT 1", now - LIFE).isEmpty()) return;
        StringBuilder pending = new StringBuilder();
        for (String[] row : members()) pending.append(" AND id NOT IN (SELECT rule FROM j_").append(checked(row[1])).append(")");
        db.exec("DELETE FROM rules WHERE started<=?" + pending, now - LIFE);
        db.exec("DELETE FROM sources WHERE rule NOT IN (SELECT id FROM rules)");
    }

    /** Idempotent replays (including after process death between INSERT and inbox ACK) retain their reference. */
    Row remember(String s, long peer, int mid, int stamp, int edit, Set<String> keys, Set<Integer> proof, int now) {
        Row[] result = new Row[1];
        db.transaction(() -> {
            expire(now);
            String candidates = "ref NOT IN (SELECT ref FROM j_" + s + ")";
            erase(s, "stamp<=? AND " + candidates, now - WINDOW);
            List<String[]> old = db.rows("SELECT * FROM m_" + s + " WHERE peer=? AND mid=?", peer,mid);
            int actualDate = stamp;
            if (!old.isEmpty()) {
                Row prior = new Row(s, old.get(0));
                if (prior.edit > edit || prior.edit == edit && pending(prior)) return;
                actualDate = Math.min(stamp, prior.date);
                if (prior.edit == edit && !keys.isEmpty()) {
                    for (String[] r : db.rows("SELECT k FROM evidence WHERE scope=? AND ref=?",s,prior.ref)) prior.keys.add(r[0]);
                    if (keys.equals(prior.keys) && (proof == null || proof.equals(prior.proof))) {
                        result[0] = prior;
                        return;
                    }
                }
                erase(s, "ref=?", prior.ref);
            }
            if (keys.isEmpty() || actualDate <= now - WINDOW || actualDate > now + 60) return;
            StringBuilder proofIds = new StringBuilder();
            if (proof != null) for (int id : proof) {
                if (proofIds.length() != 0) proofIds.append(',');
                proofIds.append(id);
            }
            byte[] nonce = new byte[16];
            new SecureRandom().nextBytes(nonce);
            String ref = hash("ref:" + s + ":" + hex(nonce));
            db.exec("INSERT INTO m_" + s + "(ref,peer,mid,stamp,edit,proof) VALUES(?,?,?,?,?,?)",
                    ref,peer,mid,actualDate,edit,proof == null ? null : proofIds.toString());
            String who = who(peer);
            for (String k : keys) db.exec("INSERT INTO evidence VALUES(?,?,?,?,?)", k,s,who,ref,actualDate);
            erase(s, "seq IN (SELECT seq FROM m_" + s + " WHERE " + candidates
                    + " ORDER BY seq DESC LIMIT -1 OFFSET " + LIMIT + ")");
            result[0] = new Row(s,db.rows("SELECT * FROM m_" + s + " WHERE ref=?",ref).get(0));
            result[0].keys.addAll(keys);
        });
        return result[0];
    }

    private static String marks(int n) {
        StringBuilder s = new StringBuilder("?");
        for (int i = 1; i < n; i++) s.append(",?");
        return s.toString();
    }

    // An unavailable participant may have been the fourth vote. Revisit only keys in
    // this recipient's bounded index which could now qualify, never chat history.
    List<Row> resume(String scope, int now) {
        List<Row> result = new ArrayList<>();
        for (String[] item : db.rows("SELECT m.*,e.k FROM m_" + scope
                + " m JOIN evidence e ON e.ref=m.ref AND e.scope=? WHERE e.stamp>? "
                + "AND m.ref NOT IN (SELECT ref FROM j_" + scope + ") GROUP BY e.k "
                + "HAVING EXISTS (SELECT 1 FROM evidence v WHERE v.k=e.k AND v.stamp>? "
                + "GROUP BY v.k HAVING count(DISTINCT v.who)>=4)"
                + " OR EXISTS (SELECT 1 FROM rules r WHERE r.k=e.k AND r.started>? AND (r.local='' OR r.local=?))",
                scope,now-WINDOW,now-WINDOW,now-LIFE,scope)) {
            Row row = new Row(scope,item);
            row.keys.add(item[7]);
            result.add(row);
        }
        return result;
    }

    // An account is never a vote. Even across 30 recipients the same Telegram sender counts once.
    List<Row> lookup(Row seed, int now) {
        Map<String,Row> rows = new LinkedHashMap<>();
        rows.put(seed.ref,seed);
        for (String k : seed.keys) {
            if (db.rows("SELECT 1 FROM evidence WHERE k=? AND stamp>? GROUP BY k HAVING count(DISTINCT who)>=4",
                    k,now-WINDOW).isEmpty()) continue;
            for (String[] scope : db.rows("SELECT DISTINCT scope FROM evidence WHERE k=? AND stamp>?",k,now-WINDOW)) {
                String s = checked(scope[0]);
                // Joint work can independently qualify locally before the other participant opts out.
                boolean localReview = s.equals(seed.scope)
                        && db.rows("SELECT id FROM rules WHERE k=? AND local=? AND started>?", k,s,now-LIFE).isEmpty()
                        && !db.rows("SELECT 1 FROM evidence WHERE k=? AND scope=? AND stamp>? GROUP BY k "
                            + "HAVING count(DISTINCT who)>=4",k,s,now-WINDOW).isEmpty();
                String filter = localReview ? "" : " AND m.ref NOT IN (SELECT ref FROM j_" + s + ")";
                for (String[] r : db.rows("SELECT m.* FROM m_" + s + " m JOIN evidence e ON m.ref=e.ref "
                        + "WHERE e.k=? AND e.stamp>?" + filter,k,now-WINDOW)) {
                    Row row = rows.get(r[1]);
                    if (row == null) rows.put(r[1], row = new Row(s,r));
                    row.keys.add(k);
                }
            }
        }
        return new ArrayList<>(rows.values());
    }

    /** All rows supplied here have just passed their own recipient's local protection check. */
    Set<String> promote(Row seed, List<Row> eligible, int now) {
        return promote(seed, eligible, now, null);
    }

    Set<String> promote(Row seed, List<Row> eligible, int now, Runnable beforeCommit) {
        Set<String> changed = new HashSet<>();
        db.transaction(() -> {
            for (String k : seed.keys) {
                Map<String, List<Row>> groups = new HashMap<>();
                List<Row> joint = new ArrayList<>();
                for (Row row : eligible) {
                    if (!row.keys.contains(k) || row.date <= now-WINDOW || db.rows(
                            "SELECT 1 FROM evidence WHERE k=? AND ref=?", k,row.ref).isEmpty()) continue;
                    List<Row> local = groups.get(row.scope);
                    if (local == null) groups.put(row.scope,local = new ArrayList<>());
                    local.add(row);
                    joint.add(row);
                }
                for (Map.Entry<String,List<Row>> entry : groups.entrySet()) {
                    activate(k,entry.getKey(),entry.getValue(),true,changed,now);
                }
                activate(k,"",joint,groups.size() > 1,changed,now);
            }
            if (beforeCommit != null) beforeCommit.run();
        });
        return changed;
    }

    private void activate(String k, String local, List<Row> rows, boolean create, Set<String> changed, int now) {
        if (rows.isEmpty()) return;
        List<String[]> active = db.rows("SELECT id FROM rules WHERE k=? AND local=? AND started>?", k,local,now-LIFE);
        String id;
        if (active.isEmpty()) {
            if (!create || rows.size() < 4) return;
            Set<String> distinct = new HashSet<>();
            for (Row row : rows) distinct.add(who(row.peer));
            if (distinct.size() < 4) return;
            db.exec("INSERT INTO rules(k,local,started) VALUES(?,?,?)", k,local,now);
            id = db.rows("SELECT last_insert_rowid()").get(0)[0];
            // Acknowledging a deletion removes the message reference, never the original votes.
            for (Row row : rows) db.exec("INSERT OR IGNORE INTO sources VALUES(?,?,?)",id,row.scope,who(row.peer));
        } else {
            id = active.get(0)[0];
        }
        for (Row row : rows) {
            db.exec("INSERT OR IGNORE INTO j_" + row.scope + " VALUES(?,?)",row.ref,id);
            changed.add(row.scope);
        }
    }

    Row next(String s, long after) {
        List<String[]> items = db.rows("SELECT * FROM m_" + s + " WHERE seq>? AND ref IN "
                + "(SELECT ref FROM j_" + s + ") ORDER BY seq LIMIT 1",after);
        if (items.isEmpty()) return null;
        Row row = new Row(s,items.get(0));
        for (String[] r : db.rows("SELECT k,local FROM rules JOIN j_" + s + " j ON j.rule=rules.id "
                + "WHERE j.ref=? ORDER BY length(local) DESC,k",row.ref)) {
            if (row.keys.isEmpty()) {
                row.target = r[0].startsWith("p");
                row.joint = r[1].isEmpty();
            }
            row.keys.add(r[0]);
        }
        return row.keys.isEmpty() ? null : row;
    }

    List<Row> dialog(Row job) {
        List<Row> result = new ArrayList<>();
        String s = job.scope;
        for (String[] r : db.rows("SELECT m.*,rules.k FROM m_" + s + " m JOIN j_" + s
                + " j ON j.ref=m.ref JOIN rules ON rules.id=j.rule WHERE peer=? ORDER BY seq",job.peer)) {
            Row row = result.isEmpty() ? null : result.get(result.size()-1);
            if (row == null || !row.ref.equals(r[1])) result.add(row = new Row(s,r));
            row.keys.add(r[7]);
        }
        return result;
    }

    boolean pending(Row row) {
        return !db.rows("SELECT 1 FROM j_" + row.scope + " WHERE ref=? LIMIT 1", row.ref).isEmpty();
    }
}

