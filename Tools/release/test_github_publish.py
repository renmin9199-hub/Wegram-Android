"""End-to-end Git and gh argv fixtures. No process or network calls."""

import hashlib
import json
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
import tempfile
import unittest
from unittest.mock import patch

import github_publish as gh
from release_common import SIGNER, architecture_apk_name, release_identity, sha256, write_json
from test_public_release import ASSET, COMMIT, NAME, TAG, TREE, WEB, manifest


BASE = "0" * 40


class GitHubTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bundle = self.root / "candidate"
        self.bundle.mkdir()
        (self.bundle / NAME).write_bytes(ASSET)
        self.m = dict(manifest(None), schemaVersion=1, buildEvidenceSha256="1" * 64,
                      signingCertificateSha256=SIGNER)
        self.m.update(release_identity("public-beta", self.m["versionName"], self.m["versionCode"], COMMIT))
        self.head, self.parent, self.tag, self.item = BASE, BASE, None, None
        self.events = []
        self.failure = None
        self.user = gh.REPOSITORY.split("/")[0]
        client = patch.object(gh.subprocess, "run", side_effect=self.command)
        self.addCleanup(client.stop)
        client.start()

    def command(self, cmd, *, env, cwd, input, capture_output, timeout):
        self.assertNotIn("GH_TOKEN", env)
        self.assertEqual(cwd, self.root)
        exe, *args = cmd
        if exe == Path("git"):
            args = args[args.index("-C") + 2:]
            what = args[0]
            if what == "rev-parse":
                out = COMMIT if args[1] == "HEAD" else TREE
            elif what == "show":
                out = self.parent
            elif what == "config":
                return CompletedProcess(cmd, 1, b"", b"")
            elif what == "ls-remote" and "--get-url" in args:
                out = gh.REMOTE
            elif what == "ls-remote":
                out = f"{self.head}\trefs/heads/main\n"
                if self.tag:
                    out += f"{self.tag}\trefs/tags/{TAG}\n"
            else:
                self.assertEqual(args[:3], ["push", "--no-follow-tags", gh.REMOTE])
                commit, ref = args[3].split(":")
                self.assertEqual(commit, COMMIT)
                if ref == gh.MAIN:
                    self.head = commit
                    self.events.append("main")
                else:
                    self.assertEqual(ref, "refs/tags/" + TAG)
                    self.tag = commit
                    self.events.append("tag")
                out = ""
        elif args[0] == "api":
            self.assertEqual(args[1:3], ["--hostname", "github.com"])
            path = args[3].removeprefix("repos/" + gh.REPOSITORY)
            if path == "user":
                data = {"login": self.user}
            elif path == "":
                data = {"full_name": gh.REPOSITORY, "default_branch": "main", "private": False,
                        "permissions": {"push": True}}
            elif path.startswith("/releases?"):
                data = [self.item] if self.item else []
                if self.failure == "stale-list":
                    data = [dict(self.item, draft=True, assets=[])]
            elif path == "/releases":
                self.assertEqual(args[5], "POST")
                self.events.append("draft")
                if self.failure == "offline":
                    return CompletedProcess(cmd, 1, b"", b"no such host: secret text")
                if self.failure == "timeout":
                    raise TimeoutExpired(cmd, timeout)
                self.item = dict(json.loads(input), id=123, assets=[])
                data = self.item
            else:
                self.assertEqual(path, "/releases/123")
                if args[5] == "PATCH":
                    self.events.append("publish")
                    self.item.update(json.loads(input))
                    if self.failure == "lost-response":
                        raise TimeoutExpired(cmd, timeout)
                data = self.item
            out = json.dumps(data)
        else:
            self.assertEqual(args[:3], ["release", "upload", TAG])
            self.assertEqual(args[4:], ["--repo", gh.REPOSITORY])
            asset = args[3]
            self.events.append(asset.name)
            if self.failure == asset.name:
                return CompletedProcess(cmd, 1, b"", b"sensitive response")
            digest = "0" * 64 if self.failure == "digest" else sha256(asset)
            self.item["assets"].append({"name": asset.name, "state": "uploaded", "size": asset.stat().st_size,
                                        "digest": "sha256:" + digest})
            out = ""
        return CompletedProcess(cmd, 0, out.encode(), b"")

    def publish(self):
        def gate(step):
            self.events.append(step)
            if self.failure == step:
                raise ValueError("gate blocked")
            if self.failure == "moved":
                self.head = BASE
        gh.publish_github(repo=self.root, bundle=self.bundle, manifest=self.m, git=Path("git"), gh=Path("gh"),
                          env={"GH_TOKEN": "never use this"}, state_dir=self.root,
                          run_preflight=lambda: gate("preflight"), resume_preflight=lambda: gate("resume"))

    def test_new_then_repeat(self):
        self.publish()
        self.assertEqual(self.events, ["main", "preflight", "tag", "draft", NAME, "publish"])
        self.events.clear()
        self.publish()
        self.assertEqual(self.events, [])

    def test_preflight_blocks_tag_and_resumes_without_pushing_main(self):
        self.failure = "preflight"
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.events, ["main", "preflight"])
        self.failure = None
        self.events.clear()
        self.publish()
        self.assertEqual(self.events, ["preflight", "tag", "draft", NAME, "publish"])

    def test_rejects_identity_and_branch_conflicts(self):
        self.user = "wrong-login"
        with self.assertRaises(ValueError):
            self.publish()
        self.user = gh.REPOSITORY.split("/")[0]
        self.parent = BASE + " " + TREE
        with self.assertRaises(ValueError):
            self.publish()
        self.tag = TREE
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.events, [])

    def test_remote_changed_during_preflight(self):
        self.failure = "moved"
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.events, ["main", "preflight"])

    def test_resuming_tag_requires_pass(self):
        self.head = self.tag = COMMIT
        self.failure = "resume"
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.events, ["resume"])

    def test_matrix_only_uploads_missing_approved_binaries(self):
        version, code = self.m["versionName"], self.m["versionCode"]
        alternate = architecture_apk_name(version, code, "x86")
        data = b"accepted alternate"
        row = dict(abi="x86", apkFileName=alternate, apkSize=len(data), apkSha256=hashlib.sha256(data).hexdigest(),
                   downloadUrl=f"{WEB}/releases/download/{TAG}/{alternate}")
        self.m.update(architectureReportSha256="1" * 64, architectureRuntimeSha256="2" * 64,
                      architectureDownloads=[row])
        (self.bundle / alternate).write_bytes(data)
        (self.bundle / "untested.apk").write_bytes(ASSET)
        (self.bundle / "SHA256SUMS.txt").write_text(
            f"{self.m['apkSha256']}  {NAME}\n{row['apkSha256']}  {alternate}\n"
            f"{self.m['apkSha256']}  untested.apk\n", encoding="utf-8")
        write_json(self.bundle / "github-assets.json",
                   {"releaseTag": TAG, "assets": list(gh.candidate_assets(self.bundle, self.m).values())})
        self.failure = alternate
        with self.assertRaises(ValueError) as problem:
            self.publish()
        self.assertNotIn("sensitive response", str(problem.exception))
        self.assertEqual(self.events, ["main", "preflight", "tag", "draft", NAME, alternate])
        self.events.clear()
        self.failure = None
        self.publish()
        self.assertEqual(self.events, ["resume", alternate, "publish"])

    def test_inconsistent_assets_never_publish_or_overwrite(self):
        self.failure = "digest"
        with self.assertRaises(ValueError):
            self.publish()
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.events.count(NAME), 1)
        self.assertNotIn("publish", self.events)

    def test_inventory_and_local_mismatch_before_push(self):
        inventory = self.bundle / "github-assets.json"
        write_json(inventory, {"releaseTag": TAG, "assets": []})
        with self.assertRaises(ValueError):
            self.publish()
        inventory.unlink()
        (self.bundle / NAME).write_bytes(b"x" * len(ASSET))
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.events, [])

    def test_uncertain_creation_cannot_duplicate_draft(self):
        self.failure = "timeout"
        with self.assertRaises(ValueError):
            self.publish()
        self.failure = None
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            self.publish()
        self.assertEqual(self.events.count("draft"), 1)

    def test_no_connection_allows_retry(self):
        self.failure = "offline"
        with self.assertRaises(ValueError):
            self.publish()
        self.failure = None
        self.publish()
        self.assertEqual(self.events[-1], "publish")

    def test_publish_response_lost(self):
        self.failure = "lost-response"
        with self.assertRaises(ValueError):
            self.publish()
        self.events.clear()
        self.publish()
        self.assertEqual(self.events, [])
        self.failure = "stale-list"
        self.publish()
        self.assertEqual(self.events, ["resume"])
        self.events.clear()
        self.failure = None
        self.item["body"] = "changed"
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.events, [])


if __name__ == "__main__":
    unittest.main()
