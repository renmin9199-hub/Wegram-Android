"""Exercise the real profile user ID resolver and clipboard guard on the host JVM."""

import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
JAVA = ROOT / "java/org/telegram/ui/WegramProfileUserId.java"
RESOURCE_KEYS = {
    "WgProfileUserId", "WgProfileUserIdCopied", "WgShowUserId", "WgShowUserIdInfo"
}

HARNESS = """
package org.telegram.ui;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.WegramDisplayPreferences;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.Components.BulletinFactory;

public final class ProfileUserIdHarness {
    private static int assertions;

    static void check(boolean result, String what) {
        if (!result) throw new AssertionError(what);
        assertions++;
    }

    public static void main(String[] args) {
        final long owner = (1L << 43) + 97;
        final long target = Long.MAX_VALUE;
        BaseFragment page = new BaseFragment(2, owner);
        TLRPC.User user = new TLRPC.User(target);
        final long id = WegramProfileUserId.resolve(page, 2, owner, target, user);
        check(id == target, "untruncated 64-bit target");

        WegramProfileUserId.copy(page, id, "9223372036854775807");
        check("9223372036854775807".contentEquals(AndroidUtilities.clipboard)
                && BulletinFactory.shown == 1, "copy exact full digits with one confirmation");

        WegramProfileUserId.copy(page, id, "9,223,372,036,854,775,807");
        WegramProfileUserId.copy(page, id, "2147483647");
        WegramProfileUserId.copy(page, id, Long.toString(owner));
        WegramProfileUserId.copy(page, 0, "0");
        check(AndroidUtilities.copies == 1 && BulletinFactory.shown == 1, "no copying formatted or stale rows");

        TLRPC.User self = new TLRPC.User(owner);
        final long ownId = WegramProfileUserId.resolve(page, 2, owner, owner, self);
        check(ownId == owner, "own profile uses slot owner ID");
        check(WegramProfileUserId.resolve(page, 2, owner, target, self) == 0, "wrong loaded target hidden");
        check(WegramProfileUserId.resolve(page, 2, owner, target, null) == 0, "missing target hidden");
        user.deleted = true;
        check(WegramProfileUserId.resolve(page, 2, owner, target, user) == 0, "deleted target hidden");
        user.deleted = false;
        check(WegramProfileUserId.resolve(page, 0, owner, target, user) == 0, "wrong slot hidden");
        page.config.owner++;
        check(WegramProfileUserId.resolve(page, 2, owner, target, user) == 0, "reused slot hidden");
        page.config.owner = owner;
        page.isFinished = true;
        check(WegramProfileUserId.resolve(page, 2, owner, target, user) == 0, "closed page hidden");
        page.isFinished = false;
        WegramDisplayPreferences.shown = false;
        check(WegramProfileUserId.resolve(page, 2, owner, target, user) == 0, "shared switch hides other IDs");
        check(WegramProfileUserId.resolve(page, 2, owner, owner, self) == 0, "shared switch hides own ID");
        WegramDisplayPreferences.shown = true;

        page.attached = false;
        WegramProfileUserId.copy(page, ownId, Long.toString(ownId));
        check(AndroidUtilities.copies == 1, "detached page cannot copy");
        page.attached = true;
        AndroidUtilities.canCopy = false;
        WegramProfileUserId.copy(page, ownId, Long.toString(ownId));
        check(BulletinFactory.shown == 1, "failed clipboard write cannot claim success");

        System.out.println("PASS " + assertions + " user ID account/target/64-bit/clipboard assertions.");
    }
}
"""

DOUBLES = {
    "android/text/TextUtils.java": """
        package android.text;
        public class TextUtils {
            public static boolean equals(CharSequence a, CharSequence b) { return b != null && a.toString().contentEquals(b); }
        }""",
    "org/telegram/messenger/AndroidUtilities.java": """
        package org.telegram.messenger;
        public class AndroidUtilities {
            public static int copies;
            public static CharSequence clipboard;
            public static boolean canCopy = true;
            public static boolean addToClipboard(CharSequence text) {
                if (!canCopy) return false;
                clipboard = text;
                copies++;
                return true;
            }
        }""",
    "org/telegram/messenger/R.java": """
        package org.telegram.messenger;
        public class R { public static class string { public static final int WgProfileUserIdCopied = 1; } }
        """,
    "org/telegram/messenger/UserObject.java": """
        package org.telegram.messenger;
        import org.telegram.tgnet.TLRPC;
        public class UserObject {
            public static boolean isDeleted(TLRPC.User user) { return user == null || user.deleted; }
        }""",
    "org/telegram/messenger/WegramDisplayPreferences.java": """
        package org.telegram.messenger;
        public class WegramDisplayPreferences {
            public static boolean shown = true;
            public static boolean showUserId() { return shown; }
        }""",
    "org/telegram/tgnet/TLRPC.java": """
        package org.telegram.tgnet;
        public class TLRPC {
            public static class User {
                public final long id;
                public boolean deleted;
                public User(long id) { this.id = id; }
            }
        }""",
    "org/telegram/ui/ActionBar/BaseFragment.java": """
        package org.telegram.ui.ActionBar;
        public class BaseFragment {
            public static class Config {
                public long owner;
                public long getClientUserId() { return owner; }
            }
            private final int account;
            public boolean isFinished, attached = true;
            public final Config config = new Config();
            public BaseFragment(int account, long owner) { this.account = account; config.owner = owner; }
            public int getCurrentAccount() { return account; }
            public Config getUserConfig() { return config; }
            public Object getContext() { return getParentActivity(); }
            public Object getParentActivity() { return attached ? this : null; }
        }""",
    "org/telegram/ui/Components/BulletinFactory.java": """
        package org.telegram.ui.Components;
        import org.telegram.ui.ActionBar.BaseFragment;
        public class BulletinFactory {
            public static int shown;
            public static BulletinFactory of(BaseFragment page) { return new BulletinFactory(); }
            public BulletinFactory createCopyBulletin(String text) {
                if (!"User ID copied".equals(text)) throw new AssertionError("copy message");
                return this;
            }
            public void show() { shown++; }
        }""",
    "org/telegram/ui/WegramUi.java": """
        package org.telegram.ui;
        import org.telegram.messenger.R;
        public class WegramUi {
            public static String text(Object context, int id) {
                if (context == null || id != R.string.WgProfileUserIdCopied) throw new AssertionError("copy label");
                return "User ID copied";
            }
        }""",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()

    with TemporaryDirectory(prefix="wg-profile-id-") as directory:
        out = Path(directory)
        fixtures = {**DOUBLES, "org/telegram/ui/ProfileUserIdHarness.java": HARNESS}
        for relative, content in fixtures.items():
            path = out / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-d", str(out), str(JAVA),
                        *map(str, out.rglob("*.java"))], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", str(out), "org.telegram.ui.ProfileUserIdHarness"], check=True)

    for values in ("values", "values-zh", "values-zh-rCN", "values-zh-rTW"):
        strings = ET.parse(ROOT / "res" / values / "wegram_profile_user_id.xml")
        names = {entry.attrib["name"] for entry in strings.findall("string") if entry.text and entry.text.strip()}
        assert names == RESOURCE_KEYS, (values, names)
    print("PASS 4 profile user ID resource variants.")


if __name__ == "__main__":
    main()
