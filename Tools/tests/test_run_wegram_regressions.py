"""Exercise scope selection without launching feature tests."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_wegram_regressions import Check, available_suites, command, selection


def java(name):
    return f"TMessagesProj/src/main/java/org/telegram/messenger/{name}.java"


class SelectionTest(unittest.TestCase):
    def test_stability_regressions_follow_their_entry_points(self):
        self.assertEqual(selection([java("MusicPlayerService")]), (["service-lifecycle"], []))
        self.assertEqual(selection(["TMessagesProj/src/main/java/org/telegram/ui/BubbleActivity.java"]),
                         (["idle-lifecycle"], []))

    def test_small_change_only_selects_related_suite(self):
        self.assertEqual(selection([java("UnreadFirstProjection")]), (["unread-first"], []))

    def test_shared_message_ingest_selects_consumers(self):
        groups, unknown = selection([java("MessagesController")])
        self.assertEqual(set(groups), {"accounts", "protection", "deleted-chats", "unreplied", "group-freeze", "news"})
        self.assertEqual(unknown, [])

    def test_unmapped_code_is_visible_and_docs_do_not_enable_business_suites(self):
        path = java("NewModule")
        self.assertEqual(selection([path, "docs/example.md"]), ([], [path]))

    def test_changed_test_and_resource_select_their_feature(self):
        groups, unknown = selection([
            "Tools/tests/wegram_unreplied_outgoing_retry_test.py",
            "TMessagesProj/src/main/res/values-zh-rCN/wegram_private_chat_protection.xml",
        ])
        self.assertEqual(set(groups), {"unreplied", "protection"})
        self.assertEqual(unknown, [])

    def test_older_source_branch_selects_only_available_features(self):
        with TemporaryDirectory() as directory:
            available = available_suites(Path(directory))
        paths = [
            "TMessagesProj/src/main/java/org/telegram/tgnet/ConnectionsManager.java",
            "TMessagesProj/jni/tgnet/Config.cpp",
        ]
        self.assertEqual(selection(paths, available=available), (["accounts", "account-backend-isolation"], []))
        self.assertEqual(selection(paths, explicit=["protection"], available=available)[0],
                         ["accounts", "protection", "account-backend-isolation"])

    def test_missing_jdk_is_not_a_pass(self):
        args, missing = command(Check("unread_first_projection_test.py"), None, {})
        self.assertIsNone(args)
        self.assertIn("JDK", missing)


if __name__ == "__main__":
    unittest.main()
