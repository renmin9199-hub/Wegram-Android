"""No real Android sessions or device I/O."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wegram_ui_acceptance as qa
import wegram_qa_clients
import wegram_qa_pending as pending


class PrivateAcceptance(unittest.TestCase):
    def test_real_pending_evidence_checks(self):
        self.assertIn("private-ui", qa.regressions.suites_for("Tools/tests/wegram_qa_pending.py"))
        self.assertTrue(pending.check_counts([9,10,9], [0,1,0]))
        self.assertFalse(pending.check_counts([9,10,9], [0,0,0]))
        self.assertFalse(pending.check_counts([9,10,9], [0,2,0]))
        self.assertFalse(pending.check_counts([9,11,9], [0,1,0]))
        self.assertFalse(pending.check_counts([9,10,10], [0,1,1]))
        row = pending.ET.Element("node", {"class":"android.view.ViewGroup", "text":"Wegram QA voice reply\nReceived at 17:01"})
        self.assertTrue(pending.is_delivered(row, "Wegram QA voice reply"))
        self.assertFalse(pending.is_delivered(row, "Wegram QA video reply"))
        row.set("text","Wegram QA voice reply\nSent at 17:01")
        self.assertFalse(pending.is_delivered(row, "Wegram QA voice reply"))

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.spec = self.root / "pair.json"
        self.spec.write_text('{"A":"usb-private-a","B":"wifi-private-b"}')
        self.args = SimpleNamespace(phase="prepare", clients=self.spec, sdk=self.root, jdk=self.root, port=15037,
                                    output=self.root, apk=self.root / "app.apk", manifest=self.root/"manifest.json")
        self.rows = qa.catalog()
        self.report = qa.new_report(self.rows)
        self.facts = {"abi": qa.ABI, "packageName": qa.PACKAGE, "versionName": "13.4.6", "versionCode":74409,
                      "signingCertificateSha256":qa.SIGNER, "apkSha256": "3"*64, "buildType":"release",
                      "diagnosticEnabled":False, "apkFileName":"app.apk", "abis":[qa.ABI], "zipalign16KiB":"PASS"}

    def test_plan_is_mapped_but_never_installs(self):
        self.assertEqual(len(qa.host_plan(self.rows)),9)
        for case in self.rows:
            self.assertTrue(all((qa.TESTS / name).is_file() for name in case["host_tests"]))
        self.assertEqual(qa.regressions.suites_for("Tools/tests/acceptance_cases.json"), {"private-ui"})
        self.assertIn("private-ui",qa.regressions.suites_for("Tools/tests/wegram_qa_capture.py"))
        with patch("builtins.print"), patch.object(qa.regressions, "execute", return_value={"status":"PASS"}), \
                patch.object(wegram_qa_clients, "Client") as client:
            self.args.phase="host"
            self.assertEqual(qa.execute(self.args, self.rows, self.report), 0)
            client.assert_not_called()
        self.assertEqual({row["status"] for row in self.report["cases"]}, {"NOT_RUN"})

    def test_old_or_different_candidate_is_blocked(self):
        self.args.manifest.write_text(json.dumps(self.facts))
        for delta in ({"versionCode":74399}, {"apkSha256":"4"*64}, {"buildType":"wegramDev"},
                      {"signingCertificateSha256":"b"*64},{"diagnosticEnabled":True}):
            with patch.object(qa, "inspect_apk", return_value=self.facts|delta), self.assertRaises(qa.Failed):
                qa.candidate(self.args)

    def test_two_transports_to_one_phone_do_not_qualify(self):
        a,b=Mock(identity=frozenset({"boot1","hardware1"})),Mock(identity=frozenset({"boot1"}))
        with patch.object(wegram_qa_clients,"Client",side_effect=[a,b]), self.assertRaises(qa.Unavailable):
            qa.connect(self.args,self.report,self.facts)
        a.prepare.assert_not_called()
        b.prepare.assert_not_called()

    def test_no_mapping_no_device_actions(self):
        self.args.clients=None
        with patch.object(qa,"candidate",return_value=self.facts), patch.object(wegram_qa_clients,"Client") as client:
            self.assertEqual(qa.execute(self.args,self.rows,self.report),2)
            client.assert_not_called()
        self.assertEqual({row["status"] for row in self.report["cases"]},{"BLOCKED"})

    def test_preparation_does_not_claim_login_or_capture_identity(self):
        a,b=Mock(identity=frozenset({"physicalA"})),Mock(identity=frozenset({"physicalB"}))
        for c in (a,b):
            c.probe.return_value={"primaryAbi":"arm64-v8a", "pageSize":4096}
            c.prepare.return_value={"status":"INSTALLED"}
        with patch.object(qa,"candidate",return_value=self.facts), patch.object(wegram_qa_clients,"Client",side_effect=[a,b]):
            self.assertEqual(qa.execute(self.args,self.rows,self.report),0)
        for c in (a,b):
            self.assertTrue(c.prepare.call_args.kwargs["install"])
        self.assertNotIn("private-",json.dumps(self.report))
        self.assertNotIn("physical",json.dumps(self.report))
        self.assertEqual({row["status"] for row in self.report["cases"]},{"BLOCKED"})
        self.assertEqual(self.report["compatibility16KB"],"NOT_VERIFIED")

    def test_single_observation_is_not_a_pass(self):
        self.args.phase="observe"
        self.args.client="A"
        rows=self.rows[:1]
        report=qa.new_report(rows)
        with patch.object(qa,"candidate",return_value=self.facts), patch.object(qa,"connect",return_value={"A":Mock()}), \
                patch("wegram_qa_capture.capture", return_value={"screenshot":"WG-01-A.png","hierarchy":"WG-01-A.xml"}):
            self.assertEqual(qa.execute(self.args,rows,report),0)
        self.assertEqual(report["cases"][0]["status"],"NOT_RUN")
        self.assertEqual(len(report["cases"][0]["evidence"]),1)


if __name__=="__main__":
    unittest.main()
