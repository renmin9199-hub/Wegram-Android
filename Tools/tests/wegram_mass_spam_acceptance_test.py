#!/usr/bin/env python3
"""Run the production detector, SQLite ledger, review and last RPC checks in one private fixture."""

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from wegram_mass_spam_keys_test import PHONE, TL, TON
from wegram_mass_spam_ledger_test import HARNESS, bridge


def build_harness(src):
    def production(name):
        code = (src / (name + ".java")).read_text("utf-8")
        return "static " + code[code.index("final class " + name + " {"):]

    # Only the database adapter changes. Every ledger statement runs on in-memory SQLite.
    spam = production("WegramMassSpam")
    spam = spam[:spam.index("private static final class Database")] + """
        static final class Database extends Bridge {
            final Database db=this;
            Database(File path){}
            void close(){}
            public List<String[]> rows(String sql, Object... args){return bridge.rows(sql,args);}
        }
        """ + spam[spam.index("private static WegramMassSpamLedger ledger;"):]
    sources = "\n".join([spam, production("WegramMassSpamKeys"), production("WegramPrivateChatSenderHistory"),
                         production("WegramPrivateChatProtection")])
    tl = TL.split("public class TLRPC {")[1].rsplit("}", 1)[0]
    tl = tl.replace("class Message {", """class Message {
        boolean out,from_scheduled,offline,legacy;
        int id,edit_date,send_state,date;
        Object guestchat_via_from;
        long via_business_bot_id;
    """).replace("class User {", """class User {
        long access_hash;
        boolean min,bot,deleted,contact,mutual_contact;
        String first_name,last_name;
    """)
    adapter = HARNESS[HARNESS.index("static final class InjectedFailure"):HARNESS.index("final Bridge db =")]
    return (TESTS / "WegramMassSpamAcceptance.java.in").read_text("utf-8").replace(
        "// PRODUCTION", sources).replace("// DATABASE", adapter).replace("// TL", tl)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    src = TESTS.parents[1] / "TMessagesProj/src/main/java/org/telegram/messenger"
    storage = (src / "MessagesStorage.java").read_text("utf-8")
    writer = storage.split("private void putMessagesInternal(", 1)[1].split("boolean databaseInTransaction", 1)[0]
    assert "WegramPrivateChatProtection.beforePrivateMessageWrite(currentAccount, messages);" in writer
    with tempfile.TemporaryDirectory(prefix="wegram-acceptance-") as tmp:
        work = Path(tmp)
        files = [src / "WegramMassSpamLedger.java"]
        for name, content in (("SpamAcceptance", build_harness(src)), ("PhoneNumberUtils", PHONE), ("WalletEngine2", TON)):
            dest = work / (name + ".java")
            dest.write_text(content,encoding="utf-8")
            files.append(dest)
        subprocess.run([args.jdk / "bin/javac", "-encoding", "UTF-8", "-d", work, *files], check=True, timeout=70)
        with subprocess.Popen([args.jdk / "bin/java", "-ea", "-cp", work, "org.telegram.messenger.SpamAcceptance"],
                              cwd=work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
            bridge(proc, ":memory:")
            if proc.wait():
                raise SystemExit(proc.returncode)
    print("PASS isolated synthetic users, in-memory SQLite and a local-only recording transport")


if __name__ == "__main__":
    main()

