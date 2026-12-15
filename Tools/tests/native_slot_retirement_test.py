"""Run the auction, join request and Gram login guards with delayed callbacks on a host JVM."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from play_payment_paths_test import method


SRC = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"

HARNESS = r"""
import java.util.*;
class SlotRetirement {
    static class UserConfig {
        static final int MAX_ACCOUNT_COUNT = 30;
        static UserConfig[] all = new UserConfig[MAX_ACCOUNT_COUNT];
        static UserConfig getInstance(int i) { return all[i]; }
        long owner, generation = 1;
        long getClientUserId() { return owner; }
        long getLocalDataSession(long id) { return id == owner ? generation : 0; }
    }
    @interface UiThread {}
    @interface Nullable {}
    static class BaseController {
        final int currentAccount;
        BaseController(int i) { currentAccount = i; }
        MessagesController getMessagesController() { return MessagesController.getInstance(currentAccount); }
        Connections getConnectionsManager() { return new Connections(); }
    }
    static class MessagesController {
        static MessagesController getInstance(int i) { return new MessagesController(); }
        long getInputPeer(long id) { return id; }
        Object getInputUser(Object u) { return u; }
        static Set<Integer> removed = new HashSet<>();
        record Prefs(int slot) {
            Prefs edit() { return this; }
            Prefs remove(String key) {
                if (!"gram_earnings_wallet_withdraws".equals(key)) throw new AssertionError(key);
                removed.add(slot);
                return this;
            }
            void apply() {}
        }
        static Prefs getMainSettings(int i) { return new Prefs(i); }
    }
    static class AndroidUtilities {
        static List<Runnable> queue = new ArrayList<>();
        static void runOnUIThread(Runnable r) { queue.add(r); }
        static void runOnUIThread(Runnable r, long ms) { queue.add(r); }
        static void cancelRunOnUIThread(Runnable r) { queue.remove(r); }
        static void flush() { var copy = new ArrayList<>(queue); queue.clear(); copy.forEach(Runnable::run); }
    }
    static class LongSparseArray<T> extends LinkedHashMap<Long, T> {
        T valueAt(int i) { return new ArrayList<>(values()).get(i); }
    }
    static class TLRPC {
        static class User {}
        static class TL_inputUserEmpty {}
        static class TL_chatInviteImporter { int date; long user_id; }
        static class TL_messages_chatInviteImporters {}
        static class TL_messages_getChatInviteImporters {
            long peer; boolean requested; int limit, flags, offset_date; String q; Object offset_user;
        }
    }
    static class TextUtils { static boolean isEmpty(String s) { return s == null || s.isEmpty(); } }
    interface RequestDelegate { void run(Object res, Object error); }
    static class Connections {
        int sendRequest(Object req, RequestDelegate done) {
            done.run(new TLRPC.TL_messages_chatInviteImporters(), null);
            return 1;
        }
    }
    @LOGIN@
    @MEMBERS@
    static class GiftAuctionController extends BaseController {
        static class AuctionInternal { Runnable resubscribe; }
        final LongSparseArray<AuctionInternal> auctions = new LongSparseArray<>();
        final List<Integer> activeAuctions = new ArrayList<>(), upgrades = new ArrayList<>();
        final LocalAccountSession login;
        @DELIVER@
        @INSTANCES@
    }
    static class Utilities { interface Callback<T> { void run(T value); } }
    static class GramWallet {
        static int reads;
        static GramWallet getInstance(int i) { ++reads; return new GramWallet(); }
        long getBalance() { return 0; }
        void invalidateState() {}
    }
    static class GramEarningsWithdraw {
        static final String PREF_WALLET_WITHDRAWS = "gram_earnings_wallet_withdraws";
        static boolean[] withdrawing = new boolean[30];
        static Object[] tracked = new Object[30], remembered = new Object[30];
        @RETIRE@
        @AWAIT@
    }
    static int delivered;
    static void fail() { throw new AssertionError("stale callback delivered"); }
    static void check(boolean ok) { if (!ok) throw new AssertionError(); }
    public static void main(String[] args) {
        for (int i = 0; i < 30; ++i) {
            UserConfig.all[i] = new UserConfig();
            UserConfig.all[i].owner = 9000000000L + i;
            GramEarningsWithdraw.withdrawing[i] = true;
            GramEarningsWithdraw.tracked[i] = GramEarningsWithdraw.remembered[i] = new Object();
        }
        for (int i = 29; i >= 0; --i) {
            var old = GiftAuctionController.getInstance(i);
            var members = MemberRequestsController.getInstance(i);
            var auction = new GiftAuctionController.AuctionInternal();
            auction.resubscribe = SlotRetirement::fail;
            old.auctions.put(7L, auction);
            old.activeAuctions.add(7);
            old.deliverIfCurrent(() -> delivered++);
            members.getImporters(7, "", null, null, (res, err) -> delivered++);
            AndroidUtilities.flush();
            check(delivered == 2 * (30 - i) && members.getCachedImporters(7) != null);
            AndroidUtilities.runOnUIThread(auction.resubscribe);
            old.deliverIfCurrent(SlotRetirement::fail);
            members.getImporters(7, "", null, null, (res, err) -> fail());
            GramEarningsWithdraw.awaitWallet(old.login, 1, Long.MAX_VALUE, 0, value -> fail());
            UserConfig.all[i].generation++;
            if (i % 2 == 0) UserConfig.all[i].owner += 100;
            GiftAuctionController.retire(i);
            MemberRequestsController.retire(i);
            GramEarningsWithdraw.retire(i);
            AndroidUtilities.flush();
            check(AndroidUtilities.queue.isEmpty() && GramWallet.reads == 30 - i);
            check(old.auctions.isEmpty() && old.activeAuctions.isEmpty() && members.getCachedImporters(7) == null);
            check(old != GiftAuctionController.getInstance(i) && members != MemberRequestsController.getInstance(i));
            check(MemberRequestsController.getInstance(i).getCachedImporters(7) == null);
            check(!GramEarningsWithdraw.withdrawing[i] && GramEarningsWithdraw.tracked[i] == null
                && GramEarningsWithdraw.remembered[i] == null && MessagesController.removed.contains(i));
            check(i == 0 || GramEarningsWithdraw.withdrawing[i - 1]);
            var next = GiftAuctionController.getInstance(i);
            var other = MemberRequestsController.getInstance(i);
            UserConfig.all[i].generation++;
            check(next != GiftAuctionController.getInstance(i) && other != MemberRequestsController.getInstance(i));
        }
        System.out.println("PASS 30 slots, identity replacement, same-owner re-login, delayed callbacks and poll retirement");
    }
}
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", help="Accepted for compatibility with the host suite")
    args = parser.parse_args()
    auction = (SRC / "messenger/GiftAuctionController.java").read_text(encoding="utf8")
    members = (SRC / "messenger/MemberRequestsController.java").read_text(encoding="utf8")
    gram = (SRC / "ui/TON/GramEarningsWithdraw.java").read_text(encoding="utf8")
    login = (SRC / "messenger/LocalAccountSession.java").read_text(encoding="utf8")
    controller = (SRC / "messenger/MessagesController.java").read_text(encoding="utf8")
    logout = method(controller, "private void finishLogout()")
    cleanup = method(controller, "public void cleanup()")
    for name in ("GiftAuctionController", "MemberRequestsController"):
        assert name + ".retire(currentAccount)" in logout
    login_activity = (SRC / "ui/LoginActivity.java").read_text(encoding="utf8")
    auth = method(login_activity, "private void onAuthSuccess(TLRPC.TL_auth_authorization res, boolean afterSignup)")
    assert "\n        cleanup();" in logout
    assert "GramEarningsWithdraw.retire(currentAccount)" in cleanup
    assert auth.index("MessagesController.getInstance(currentAccount).cleanup();") < auth.index("setCurrentUser(res.user)")
    assert auction.count("sendRequestTyped(") == auction.count("this::deliverIfCurrent") > 0
    assert method(gram, "private static void doWithdraw(").count("!login.isCurrent()") == 3
    assert method(gram, "private static void poll(").count("tracked[t.account] != t") >= 2
    harness = HARNESS.replace("@LOGIN@", login[login.index("public record"):])
    harness = harness.replace("@MEMBERS@", "static " + members[members.index("public class"):members.index("public void onPendingRequestsUpdated")] + "}")
    harness = harness.replace("@DELIVER@", method(auction, "private void deliverIfCurrent("))
    harness = harness.replace("@INSTANCES@", auction[auction.index("private GiftAuctionController("):auction.rindex("}")])
    harness = harness.replace("@RETIRE@", method(gram, "public static void retire("))
    harness = harness.replace("@AWAIT@", method(gram, "private static void awaitWallet("))
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "SlotRetirement.java"
        source.write_text(harness, encoding="utf8")
        subprocess.run([args.java, "-Dfile.encoding=UTF-8", str(source)], check=True)


if __name__ == "__main__":
    main()
