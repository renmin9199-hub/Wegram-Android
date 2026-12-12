"""Exercise the production Stars quote and confirmation paths with stubbed Android UI."""

import argparse
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "TMessagesProj/src/main/java/org/telegram"
HARNESS = """
import java.util.*;
import java.util.function.*;

public class PaidForwardQuoteTest {
    // PRODUCTION QUOTE

    static final class MessagesStorage {
        // PRODUCTION TOPIC KEY
    }

    static class Utilities {
        interface Callback<T> { void run(T value); }
    }

    static class MessagesController {
        final Map<Long, Long> rates = new HashMap<>();
        final SharedPreferences settings = new SharedPreferences();
        static MessagesController controller;
        static MessagesController getInstance(int account) { return controller; }
        long getSendPaidMessagesStars(long dialog) { return rates.getOrDefault(dialog, 0L); }
        SharedPreferences getMainSettings() { return settings; }
        boolean isUserContactBlocked(long dialog) { return dialog == 15; }
    }

    static class SharedPreferences {
        final Map<String, Long> values = new HashMap<>();
        long getLong(String key, long fallback) { return values.getOrDefault(key, fallback); }
        Editor edit() { return new Editor(); }
        class Editor {
            void putLong(String key, long value) { values.put(key, value); }
            void apply() {}
        }
    }

    static class DialogObject {
        static long getMessagesStarsPrice(boolean blocked) { return blocked ? 7 : 0; }
        static String getShortName(int account, long dialog) { return Long.toString(dialog); }
    }

    static class UserConfig {
        static UserConfig config;
        static UserConfig getInstance(int account) { return config; }
        long owner = 11;
        long session = 91;
        long getClientUserId() { return owner; }
        long getLocalDataSession(long expectedOwner) { return expectedOwner == owner ? session : 0; }
    }

    static class StarsController {
        static StarsController controller;
        static StarsController getInstance(int account) { return controller; }
        final Map<Long, Integer> sendingMessagesCount = new HashMap<>();
        final Map<Long, Long> justAgreedToNotAskDialogs = new HashMap<>();
        final Balance balance = new Balance();
        Runnable pendingBalance;
        boolean balanceAvailable() { return balance.amount >= 0; }
        Balance getBalance() { return balance; }
        void invalidateBalance(Runnable callback) { pendingBalance = callback; }
    }

    static class Balance { long amount = 1000; }
    static class Activity {}
    static class AndroidUtilities {
        static Activity activity;
        static Activity getActivity() { return activity; }
    }
    static class LaunchActivity {
        static BaseFragment getSafeLastFragment() { return null; }
    }
    static class BaseFragment {
        boolean hasShownSheet() { return false; }
        Theme.ResourcesProvider getResourceProvider() { return null; }
    }
    static class PhotoViewer {
        static PhotoViewer getInstance() { return new PhotoViewer(); }
        boolean isVisible() { return false; }
    }
    static class Theme { interface ResourcesProvider {} }
    static class DarkThemeResourceProvider implements Theme.ResourcesProvider {}
    static class SpannableStringBuilder {
        final StringBuilder value = new StringBuilder();
        void append(String text) { value.append(text); }
        public String toString() { return value.toString(); }
    }
    static class R {
        static class string {
            static final int ErrorOccurred = 1, MessageLockedStarsConfirmTitle = 2;
            static final int MessageLockedStarsConfirmMessageDontAsk = 3;
        }
    }
    static class LocaleController {
        static String formatPluralStringComma(String key, int count, Object... args) {
            return key + "=" + count + (args.length == 0 ? "" : Arrays.toString(args));
        }
    }
    static class StarsIntroActivity {
        static class StarsNeededSheet {
            static final int TYPE_PRIVATE_MESSAGE = 1;
            StarsNeededSheet(Activity activity, Theme.ResourcesProvider theme, long amount, int type,
                    String name, Runnable done, long dialog) {
                topUpAmount = amount;
                topUpDialog = dialog;
                topUpComplete = done;
            }
            void show() {}
        }
    }

    static Utilities.Callback<Boolean> confirm;
    static String dialogText, buttonText;
    static Runnable topUpComplete;
    static long topUpAmount, topUpDialog;
    static HashMap<Long, Long> result;
    static int sends, errors, checks;

    static String getString(int id) { return Integer.toString(id); }
    static String replaceTags(String value) { return value; }
    static void showSimpleAlert(BaseFragment fragment, String message) { errors++; }
    static void showAlertWithCheckboxWithBalance(Activity activity, String title, SpannableStringBuilder message,
            String checkbox, String button, Utilities.Callback<Boolean> action, Theme.ResourcesProvider theme) {
        confirm = action;
        dialogText = message.toString();
        buttonText = button;
    }

    static void record(HashMap<Long, Long> prices) {
        sends++;
        result = prices;
    }
    static void check(boolean ok) {
        checks++;
        if (!ok) throw new AssertionError("Quote assertion " + checks);
    }
    static void setup() {
        MessagesController.controller = new MessagesController();
        UserConfig.config = new UserConfig();
        StarsController.controller = new StarsController();
        AndroidUtilities.activity = new Activity();
        confirm = null;
        topUpComplete = null;
        sends = 0;
        errors = 0;
    }
    static ArrayList<MessagesStorage.TopicKey> topics() {
        return new ArrayList<>(List.of(MessagesStorage.TopicKey.of(-200, 10),
                MessagesStorage.TopicKey.of(-200, 11), MessagesStorage.TopicKey.of(-200, 10),
                MessagesStorage.TopicKey.of(15, 0), MessagesStorage.TopicKey.of(16, 0)));
    }

    public static void main(String[] args) {
        setup();
        MessagesController.controller.rates.put(-200L, 11L);
        check(ensurePaidMessagesMultiConfirmationTopicKeys(0, topics(), 4, PaidForwardQuoteTest::record));
        check(dialogText.contains("MessageLockedStarsConfirmMessageMulti1=2"));
        check(dialogText.contains("MessageLockedStarsConfirmMessageMulti2=116"));
        check(dialogText.contains("MessageLockedStarsConfirmMessageMulti2Messages=12"));
        check(buttonText.equals("MessageLockedStarsConfirmMessagePay=12"));
        check(sends == 0);
        check(StarsController.controller.sendingMessagesCount.isEmpty());
        StarsController.controller.balance.amount = 115;
        confirm.run(false);
        check(sends == 0 && topUpAmount == 116 && topUpDialog == -200);
        topUpComplete.run();
        check(sends == 1 && result.get(-200L) == 11 && result.get(15L) == 7 && result.get(16L) == 0);
        check(StarsController.controller.sendingMessagesCount.get(-200L) == 8);

        setup();
        MessagesController.controller.rates.put(-200L, 11L);
        check(ensurePaidMessagesMultiConfirmationTopicKeys(0, topics(), 4, PaidForwardQuoteTest::record));
        MessagesController.controller.rates.put(-200L, 12L);
        confirm.run(true);
        check(sends == 0 && dialogText.contains("MessageLockedStarsConfirmMessageMulti2=124"));
        check(MessagesController.controller.settings.values.isEmpty());
        confirm.run(true);
        check(sends == 1 && result.get(-200L) == 12);
        check(MessagesController.controller.settings.values.get("ask_paid_message_-200_price") == 12);

        setup();
        MessagesController.controller.rates.put(-200L, 11L);
        StarsController.controller.balance.amount = -1;
        ensurePaidMessagesMultiConfirmationTopicKeys(0, topics(), 4, PaidForwardQuoteTest::record);
        confirm.run(false);
        MessagesController.controller.rates.put(-200L, 13L);
        StarsController.controller.balance.amount = 1000;
        StarsController.controller.pendingBalance.run();
        check(sends == 0 && dialogText.contains("MessageLockedStarsConfirmMessageMulti2=132"));
        UserConfig.config.session++;
        confirm.run(false);
        check(sends == 0);

        setup();
        check(ensurePaidMessagesMultiConfirmationWithCounts(0, Map.of(15L, 2, -200L, 1), PaidForwardQuoteTest::record));
        check(dialogText.contains("MessageLockedStarsConfirmMessageMulti2=14"));
        check(dialogText.contains("MessageLockedStarsConfirmMessageMulti2Messages=2"));
        confirm.run(false);
        check(sends == 1 && result.get(15L) == 7);

        setup();
        AndroidUtilities.activity = null;
        check(ensurePaidMessagesMultiConfirmation(0, new ArrayList<>(List.of(15L)), 1, PaidForwardQuoteTest::record));
        check(confirm == null && sends == 0);
        check(!ensurePaidMessagesMultiConfirmation(0, new ArrayList<>(List.of(16L)), 1, PaidForwardQuoteTest::record));
        check(sends == 1);

        setup();
        MessagesController.controller.rates.put(-200L, Long.MAX_VALUE);
        check(ensurePaidMessagesMultiConfirmationTopicKeys(0, topics(), 4, PaidForwardQuoteTest::record));
        check(errors == 1 && confirm == null && sends == 0);
        MessagesController.controller.rates.put(-200L, 11L);
        check(ensurePaidMessagesMultiConfirmationTopicKeys(0, topics(), Integer.MAX_VALUE, PaidForwardQuoteTest::record));
        check(errors == 2 && confirm == null && sends == 0);

        System.out.println("PASS " + checks + " production Stars forwarding quote and confirmation assertions.");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()
    alerts = (JAVA / "ui/Components/AlertsCreator.java").read_text(encoding="utf-8")
    start = alerts.index("    public static boolean ensurePaidMessagesMultiConfirmationTopicKeys(")
    end = alerts.index("    public static boolean needsPaidMessageAlert(", start)
    storage = (JAVA / "messenger/MessagesStorage.java").read_text(encoding="utf-8")
    topic = storage[storage.index("    public static class TopicKey {"):storage.rindex("}")]
    implementation = HARNESS.replace("// PRODUCTION QUOTE", alerts[start:end]).replace("// PRODUCTION TOPIC KEY", topic)
    with tempfile.TemporaryDirectory(prefix="wegram-paid-forward-") as path:
        source = Path(path) / "PaidForwardQuoteTest.java"
        source.write_text(implementation, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-encoding", "UTF-8", "-d", path, str(source)], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", path, source.stem], check=True)


if __name__ == "__main__":
    main()
