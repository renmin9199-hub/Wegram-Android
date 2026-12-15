"""Exercise the actual CacheFetcher with deterministic login changes and delayed I/O."""
import argparse
from pathlib import Path
import subprocess
import tempfile


PRODUCTION = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram/messenger/CacheFetcher.java"
STUBS = {
    "android/content/SharedPreferences.java": "package android.content; public interface SharedPreferences {}",
    "android/os/Looper.java": """
        package android.os;
        public class Looper {
            static final Looper MAIN = new Looper(), WORKER = new Looper();
            public static boolean onMain = true;
            public static Looper myLooper() { return onMain ? MAIN : WORKER; }
            public static Looper getMainLooper() { return MAIN; }
        }
    """,
    "android/util/Pair.java": """
        package android.util;
        import java.util.Objects;
        public class Pair<A,B> {
            public final A first; public final B second;
            public Pair(A first, B second) { this.first = first; this.second = second; }
            public static <A,B> Pair<A,B> create(A a, B b) { return new Pair<>(a, b); }
            public int hashCode() { return Objects.hashCode(first) ^ Objects.hashCode(second); }
            public boolean equals(Object obj) {
                return obj instanceof Pair<?,?> p && Objects.equals(first, p.first) && Objects.equals(second, p.second);
            }
        }
    """,
}

HARNESS = """
package org.telegram.messenger;
import android.os.Looper;
import java.util.*;

class Utilities {
    interface Callback<T> { void run(T t); }
    interface Callback2<T,U> { void run(T t, U u); }
    interface Callback4<A,B,C,D> { void run(A a,B b,C c,D d); }
}
class UserConfig {
    static final int MAX_ACCOUNT_COUNT = 30;
    static final UserConfig[] slots = new UserConfig[MAX_ACCOUNT_COUNT];
    static UserConfig getInstance(int slot) {
        if (slots[slot] == null) slots[slot] = new UserConfig();
        return slots[slot];
    }
    long userId, generation = 1;
    long getSessionGeneration() { return generation; }
    long getClientUserId() { return userId; }
    void replace(long id) { userId = id; generation++; }
}
class AndroidUtilities {
    static final ArrayDeque<Runnable> pending = new ArrayDeque<>();
    static void runOnUIThread(Runnable action) { pending.add(action); }
    static void drain() {
        for (int steps=0; !pending.isEmpty(); steps++) {
            if (steps>100) throw new AssertionError("unbounded repost");
            pending.remove().run();
        }
    }
    static void worker(Runnable action) {
        Looper.onMain = false;
        try { action.run(); } finally { Looper.onMain = true; }
    }
}

public class CacheSessionTest extends CacheFetcher<String,String> {
    static final int SLOT = 29;
    static final long A = 5_000_000_001L, B = A + (1L<<32);
    static final UserConfig user = UserConfig.getInstance(SLOT);
    final List<Utilities.Callback2<Long,String>> disk = new ArrayList<>();
    final List<Utilities.Callback4<Boolean,String,Long,Boolean>> rpc = new ArrayList<>();
    final List<String> events = new ArrayList<>(), writes = new ArrayList<>();
    boolean deferDisk, preview;

    protected boolean emitLocal(String args) { return preview; }
    protected void getLocal(int account, String args, Utilities.Callback2<Long,String> done) {
        if (deferDisk) disk.add(done);
        else done.run(0L,null);
    }
    protected void getRemote(int account, String args, long hash, Utilities.Callback4<Boolean,String,Long,Boolean> done) {
        rpc.add(done);
    }
    protected void setLocal(int account,String args,String data,long hash) { writes.add(account + "/" + data); }
    void ask(int account, String args, String label) {
        fetch(account,args, answer -> events.add(label + "/" + answer));
        AndroidUtilities.drain();
    }
    void finish(int index, String answer) {
        AndroidUtilities.worker(() -> rpc.get(index).run(false,answer,1L,true));
        AndroidUtilities.drain();
    }

    static void crossing(long oldOwner, long nextOwner, boolean late) {
        CacheSessionTest t = new CacheSessionTest();
        user.replace(oldOwner);
        t.ask(SLOT,null,"old");
        t.ask(SLOT,null,"old-duplicate");
        assert t.rpc.size()==1;
        user.replace(nextOwner);
        t.forceRequest(SLOT,null);
        t.ask(SLOT,null,"new");
        assert t.rpc.size()==2 : "dropped old request must not block a new login";
        if (late) t.finish(0,"stale");
        t.ask(SLOT,null,"new-duplicate");
        assert t.events.isEmpty() && t.writes.isEmpty() && t.rpc.size()==2 : "stale response consumed new waiters";
        t.finish(1,"ok");
        assert t.events.equals(List.of("new/ok","new-duplicate/ok")) && t.writes.equals(List.of("29/ok"));
        t.ask(SLOT,null,"cached");
        assert t.rpc.size()==2 && t.events.get(2).equals("cached/ok");
        user.replace(A);
        t.ask(SLOT,null,"refresh");
        assert t.rpc.size()==3 && t.events.size()==3 : "another login must not inherit data or throttle";
        t.finish(2,"fresh");
        assert t.events.get(3).equals("refresh/fresh");
    }
    static void diskAndNetwork() {
        CacheSessionTest t = new CacheSessionTest();
        t.deferDisk = t.preview = true;
        user.replace(A);
        t.ask(SLOT,"config","old");
        user.replace(B);
        t.ask(SLOT,"config","new");
        AndroidUtilities.worker(() -> t.disk.get(0).run(1L,"old-disk"));
        AndroidUtilities.drain();
        assert t.disk.size()==2 && t.rpc.isEmpty() && t.events.isEmpty() : "old disk lookup launched an RPC";
        AndroidUtilities.worker(() -> t.disk.get(1).run(2L,"preview"));
        AndroidUtilities.drain();
        assert t.events.equals(List.of("new/preview"));
        t.finish(0,"updated");
        assert t.events.equals(List.of("new/preview","new/updated"));
    }
    static void betweenQueues() {
        CacheSessionTest t = new CacheSessionTest();
        user.replace(A);
        t.ask(SLOT,"config","stale");
        AndroidUtilities.worker(() -> t.rpc.get(0).run(false,"stale",1L,true));
        user.replace(B);
        AndroidUtilities.drain();
        assert t.events.isEmpty() : "retired callback reached the UI";
        t.ask(SLOT,"config","current");
        t.finish(1,"ok");
        assert t.events.equals(List.of("current/ok"));
    }
    static void independent() {
        CacheSessionTest t = new CacheSessionTest();
        UserConfig.getInstance(0).replace(A);
        user.replace(B);
        t.ask(0,"config","primary");
        t.ask(SLOT,"config","retired");
        user.replace(A);
        t.ask(SLOT,"config","current");
        t.ask(0,"config","primary2");
        assert t.rpc.size()==3;
        t.finish(0,"zero");
        t.finish(2,"other");
        t.finish(1,"ignored");
        assert t.events.equals(List.of("primary/zero","primary2/zero","current/other"));
        assert t.writes.equals(List.of("0/zero","29/other"));
    }
    static void deferredStart() {
        CacheSessionTest t = new CacheSessionTest();
        user.replace(A);
        AndroidUtilities.worker(() -> t.fetch(SLOT,null, value -> t.events.add("old")));
        user.replace(B);
        AndroidUtilities.drain();
        assert t.rpc.isEmpty() : "retired background submission cannot start as a new login";
        AndroidUtilities.worker(() -> t.fetch(SLOT,null, value -> t.events.add(value)));
        AndroidUtilities.drain();
        t.finish(0,"live");
        assert t.events.equals(List.of("live"));
    }
    static void callbackReentry() {
        CacheSessionTest t = new CacheSessionTest();
        user.replace(A);
        t.fetch(SLOT,null, value -> {
            user.replace(B);
            t.fetch(SLOT,null, answer -> t.events.add(answer));
        });
        t.ask(SLOT,null,"should-be-retired");
        t.finish(0,"old");
        assert t.events.isEmpty() && t.rpc.size()==2 : "reentrant login change must retire remaining waiters";
        t.finish(1,"new");
        assert t.events.equals(List.of("new"));
    }
    public static void main(String[] args) {
        crossing(0,A,false);
        crossing(A,B,true);
        crossing(A,A,true);
        diskAndNetwork();
        betweenQueues();
        independent();
        deferredStart();
        callbackReentry();
        System.out.println("PASS CacheFetcher anonymous login, replacement, same-user login, dropped/late RPC, disk and UI delays, coalescing and isolated slots");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wg-cache-session-") as tmp:
        files = [PRODUCTION]
        for name, source in {**STUBS, "org/telegram/messenger/CacheSessionTest.java": HARNESS}.items():
            path = Path(tmp, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
            files.append(path)
        subprocess.run([args.jdk / "bin/javac", "-encoding", "UTF-8", "-d", tmp, *files], check=True, timeout=50)
        subprocess.run([args.jdk / "bin/java", "-ea", "-cp", tmp, "org.telegram.messenger.CacheSessionTest"],
                       check=True, timeout=35)


if __name__ == "__main__":
    main()
