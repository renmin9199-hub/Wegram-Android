"""Local fixtures for the anonymous publication checks. No network is used."""

import hashlib
import json
import unittest

from public_release import APK_FIELDS, Response, verify_github, verify_preflight, verify_public, verify_update_feed
from release_common import format_release_notes


REPO = "renmin9199-hub/Wegram-Android"
API = f"https://api.github.com/repos/{REPO}"
WEB = f"https://github.com/{REPO}"
CATALOG = f"{API}/releases?per_page=100&page=1"
ASSET = b"A signed APK shape for an isolated network test."
ALTERNATE_ASSET = b"A signed x86 APK shape for an isolated network test."
SOURCE = b'{"versionCode":73859,"files":[]}'
COMMIT = "a" * 40
TREE = "b" * 40
TAG = "v13.2.2-beta.73859"
NAME = "Wegram-13.2.2-73859-arm64.apk"
DOWNLOAD = f"{WEB}/releases/download/{TAG}/{NAME}"
RELEASE = f"{WEB}/releases/tag/{TAG}"
GITHUB_RELEASE = f"{API}/releases/tags/{TAG}"
GITHUB_REF = f"{API}/git/ref/tags/{TAG}"
GITHUB_MAIN = f"{API}/git/ref/heads/main"
GITHUB_COMMIT = f"{API}/git/commits/{COMMIT}"
GITHUB_SOURCE = f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/WEGRAM_SOURCE_MANIFEST.json"
CDN = "https://release-assets.githubusercontent.com/asset/identity?signature=synthetic"
ZH = "https://wegram.cc/zh/"
EN = "https://wegram.cc/"
EN_LEGACY = "https://wegram.cc/en/"
MIRROR = f"https://download.wegram.cc/{NAME}"
FEED = "https://wegram.cc/updates/android.json"
FEED_HEADERS = {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"}
TIME = "2026-12-05T12:00:00Z"


class FixtureTransport:
    def __init__(self):
        self.routes = {}
        self.requests = []

    def set(self, url, body, *, status=200, final=None, headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.routes[url] = Response(final or url, headers or {}, body, status)

    def get(self, url, *, limit, output=None, missing_ok=False):
        self.requests.append(url)
        response = self.routes[url]
        if response.status != 200 and not (response.status == 404 and missing_ok):
            raise ValueError(f"HTTP {response.status} from {url}")
        if output is not None:
            output.write_bytes(response.body)
        return response


def manifest(release_time=TIME):
    return {
        "releaseChannel": "public-beta", "releaseTag": TAG, "releaseTitle": "Wegram 13.2.2 (73859)",
        "releaseTime": release_time, "buildTime": "2026-12-05T11:00:00Z", "buildType": "release",
        "gitCommit": COMMIT, "gitTree": TREE, "sourceManifestSha256": hashlib.sha256(SOURCE).hexdigest(),
        "sourceUrl": f"{WEB}/tree/{COMMIT}", "downloadUrl": DOWNLOAD,
        "releaseNotes": {"en": "English changes.", "zh": "中文更新。"},
        "apkFileName": NAME, "apkSize": len(ASSET), "apkSha256": hashlib.sha256(ASSET).hexdigest(),
        "signingCertificateSha256": "c" * 64, "packageName": "app.wegram.android.beta", "versionName": "13.2.2",
        "versionCode": 73859, "minSdk": 23, "targetSdk": 36, "abi": "arm64-v8a", "diagnosticEnabled": False,
    }


def website(manifest, *, download=DOWNLOAD, version="13.2.2 (73859)", locale="zh", notes=None, show_alternates=True):
    alternates = "".join(
        f'<a data-wegram-download href="{item["downloadUrl"]}">{item["abi"]}</a>'
        for item in manifest.get("architectureDownloads", ())
    ) if show_alternates else ""
    return f'''<!doctype html><html lang="{locale}"><body><section id="download">
    <script id="wegram-release" type="application/json">{json.dumps(manifest)}</script>
    <p id="apk-version">{version}</p><code id="apk-filename">{NAME}</code>
    <code id="apk-size" data-bytes="{manifest['apkSize']}">{manifest['apkSize']} bytes</code>
    <code id="apk-checksum">{manifest['apkSha256']}</code>
    <code id="apk-signing-certificate">{manifest['signingCertificateSha256']}</code>
    <span id="apk-min-sdk" data-sdk="23">Android 6.0 (API 23)</span><span id="apk-abi">ARM64 (arm64-v8a)</span>
    <p id="apk-release-notes">{notes if notes is not None else manifest['releaseNotes'][locale]}</p>
    <a data-wegram-download href="{download}">Download</a>{alternates}<a href="{RELEASE}">Release notes</a>
    <a href="{manifest['sourceUrl']}">Source</a></section></body></html>'''


class PublicReleaseTests(unittest.TestCase):
    def setUp(self):
        self.manifest = manifest()
        self.config = {"repository": REPO, "websitePages": [ZH, EN], "mirrors": [{"url": MIRROR}], "updateFeed": FEED}
        self.transport = FixtureTransport()
        self.release = {
            "name": self.manifest["releaseTitle"], "draft": False, "prerelease": True, "tag_name": TAG,
            "published_at": TIME, "html_url": RELEASE, "body": format_release_notes(self.manifest),
            "assets": [{"name": NAME, "size": len(ASSET), "digest": "sha256:" + self.manifest["apkSha256"],
                        "state": "uploaded", "browser_download_url": DOWNLOAD}],
        }
        self.transport.set(CATALOG, [self.release])
        self.transport.set(GITHUB_RELEASE, self.release)
        self.set_tag(COMMIT)
        self.set_main(COMMIT)
        self.transport.set(GITHUB_COMMIT, {"sha": COMMIT, "tree": {"sha": TREE}})
        self.transport.set(GITHUB_SOURCE, SOURCE)
        self.transport.set(DOWNLOAD, ASSET, final=CDN, headers={"Content-Disposition": f'attachment; filename="{NAME}"'})
        self.transport.set(MIRROR, ASSET)
        self.transport.set(ZH, website(self.manifest))
        self.transport.set(EN, website(self.manifest, locale="en"))
        self.set_feed()
        self.checked_apks = []

    def set_feed(self, *, final=None, headers=FEED_HEADERS, **changes):
        data = {
            "schemaVersion": 1, "releaseChannel": "public-beta",
            "packageName": "app.wegram.android.beta", "versionName": "13.2.2", "versionCode": 73859,
            "abi": "arm64-v8a", "sizeBytes": len(ASSET), "sha256": self.manifest["apkSha256"],
            "signingCertificateSha256": self.manifest["signingCertificateSha256"], "apkUrl": DOWNLOAD,
        }
        data.update(changes)
        self.transport.set(FEED, data, final=final, headers=headers)

    def set_tag(self, sha):
        self.transport.set(GITHUB_REF, {"ref": f"refs/tags/{TAG}", "object": {"type": "commit", "sha": sha}})

    def set_main(self, sha):
        self.transport.set(GITHUB_MAIN, {"ref": "refs/heads/main", "object": {"type": "commit", "sha": sha}})

    def prepare_alternate(self):
        name = NAME.replace("-arm64.apk", "-x86.apk")
        url = DOWNLOAD.replace(NAME, name)
        alternate = {"abi": "x86", "apkFileName": name, "apkSize": len(ALTERNATE_ASSET),
                     "apkSha256": hashlib.sha256(ALTERNATE_ASSET).hexdigest(), "downloadUrl": url}
        self.manifest["architectureDownloads"] = [alternate]
        self.release["assets"].append({"name": name, "size": alternate["apkSize"],
                                       "digest": "sha256:" + alternate["apkSha256"],
                                       "state": "uploaded", "browser_download_url": url})
        self.release["body"] = format_release_notes(self.manifest)
        self.transport.set(GITHUB_RELEASE, self.release)
        self.transport.set(url, ALTERNATE_ASSET)
        self.transport.set(ZH, website(self.manifest))
        self.transport.set(EN, website(self.manifest, locale="en"))
        return alternate

    def inspect(self, path, *, abi=None):
        expected = self.manifest
        if abi is not None:
            alternate = next(item for item in self.manifest["architectureDownloads"] if item["abi"] == abi)
            expected = {**expected, **alternate}
        self.assertEqual(path.read_bytes(), ASSET if abi is None else ALTERNATE_ASSET)
        self.assertEqual(path.name, expected["apkFileName"])
        self.checked_apks.append(path)
        return {field: expected[field] for field in APK_FIELDS}

    def public(self):
        return verify_public(self.manifest, config=self.config, inspect_apk=self.inspect, transport=self.transport)

    def github(self, inspect=None):
        return verify_github(self.manifest, config=self.config, inspect_apk=inspect or self.inspect, transport=self.transport)

    def prepare_preflight(self):
        self.manifest["releaseTime"] = None
        self.transport.set(CATALOG, [{"tag_name": "v13.2.2-beta.73759", "draft": False}])
        self.transport.set(GITHUB_RELEASE, b"", status=404)
        self.transport.set(GITHUB_REF, b"", status=404)

    def test_normal_public_all_surfaces(self):
        result = self.public()
        self.assertEqual(result["updateFeed"]["status"], "PASS")
        self.assertEqual(result["updateFeed"]["apkUrl"], DOWNLOAD)
        self.assertEqual(len(result["websitePages"]), 2)
        self.assertEqual(result["githubApk"]["finalUrl"], CDN.split("?")[0])
        self.assertEqual(result["mirrors"][0]["sha256"], self.manifest["apkSha256"])
        self.assertEqual(len(self.checked_apks), 2)

    def test_normal_preflight(self):
        self.prepare_preflight()
        result = verify_preflight(self.manifest, config=self.config, transport=self.transport)
        self.assertEqual(result["priorPublicVersionCode"], 73759)
        self.assertEqual(result["githubMainCommit"], COMMIT)
        self.assertNotIn(DOWNLOAD, self.transport.requests)

    def test_wrong_main_blocks_publication(self):
        self.set_main("d" * 40)
        with self.assertRaisesRegex(ValueError, "GitHub main"):
            self.github()
        self.assertNotIn(DOWNLOAD, self.transport.requests)
        self.prepare_preflight()
        with self.assertRaisesRegex(ValueError, "GitHub main"):
            verify_preflight(self.manifest, config=self.config, transport=self.transport)

    def test_wrong_tag_target(self):
        self.set_tag("e" * 40)
        with self.assertRaisesRegex(ValueError, "wrong commit"):
            self.github()

    def test_annotated_tag_resolves_to_commit(self):
        sha = "d" * 40
        self.transport.set(GITHUB_REF, {"ref": f"refs/tags/{TAG}", "object": {"type": "tag", "sha": sha}})
        self.transport.set(f"{API}/git/tags/{sha}", {"sha": sha, "object": {"type": "commit", "sha": COMMIT}})
        self.assertEqual(self.github()["githubTagCommit"], COMMIT)

    def test_existing_tag_cannot_be_moved(self):
        self.prepare_preflight()
        self.set_tag(COMMIT)
        with self.assertRaisesRegex(ValueError, "preexisting release tag"):
            verify_preflight(self.manifest, config=self.config, transport=self.transport)

    def test_public_rollback(self):
        self.prepare_preflight()
        self.transport.set(CATALOG, [{"tag_name": "v13.2.2-beta.73869", "draft": False}])
        with self.assertRaisesRegex(ValueError, "increase beyond"):
            verify_preflight(self.manifest, config=self.config, transport=self.transport)

    def test_github_digest_mismatch(self):
        self.release["assets"][0]["digest"] = "sha256:" + "0" * 64
        self.transport.set(GITHUB_RELEASE, self.release)
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.github()

    def test_wrong_git_tree(self):
        self.transport.set(GITHUB_COMMIT, {"sha": COMMIT, "tree": {"sha": "e" * 40}})
        with self.assertRaisesRegex(ValueError, "tree does not match"):
            self.github()

    def test_stale_source_manifest(self):
        self.transport.set(GITHUB_SOURCE, b'{"versionCode":73209}')
        with self.assertRaisesRegex(ValueError, "source manifest content hash"):
            self.github()

    def test_release_notes_mismatch(self):
        self.release["body"] = self.release["body"].replace("73859", "73209")
        self.transport.set(GITHUB_RELEASE, self.release)
        with self.assertRaisesRegex(ValueError, "title or notes"):
            self.github()

    def test_website_display_new_but_link_old(self):
        self.transport.set(EN, website(self.manifest, download=DOWNLOAD.replace("73859", "73759"), locale="en"))
        with self.assertRaisesRegex(ValueError, "Unexpected APK, notes, or source link"):
            self.public()

    def test_website_visible_version_mismatch(self):
        self.transport.set(ZH, website(self.manifest, version="13.2.2 (73759)"))
        with self.assertRaisesRegex(ValueError, "Visible release details"):
            self.public()

    def test_website_visible_notes_mismatch(self):
        self.transport.set(EN, website(self.manifest, locale="en", notes="Earlier changes."))
        with self.assertRaisesRegex(ValueError, "Visible release details"):
            self.public()

    def test_website_redirect_to_wrong_locale(self):
        self.transport.set(EN, website(self.manifest), final=ZH)
        with self.assertRaisesRegex(ValueError, "wrong language"):
            self.public()

    def test_legacy_english_home_redirects_to_default_english_home(self):
        self.config["websitePages"].append(EN_LEGACY)
        self.transport.set(EN_LEGACY, website(self.manifest, locale="en"), final=EN)
        result = self.public()
        self.assertEqual(result["websitePages"][-1]["finalUrl"], EN)

    def test_unapproved_extensionless_download_button(self):
        self.transport.set(EN, website(self.manifest, locale="en").replace(
            "</section>", '<a data-wegram-download href="https://files.wegram.cc/stale">Download</a></section>'))
        with self.assertRaisesRegex(ValueError, "Unexpected APK, notes, or source link"):
            self.public()

    def test_github_and_r2_byte_mismatch(self):
        self.transport.set(MIRROR, b"!" + ASSET[1:])
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            self.public()

    def test_cdn_old_cached_apk(self):
        self.transport.set(DOWNLOAD, b"!" + ASSET[1:], final=CDN, headers={"Content-Disposition": f'attachment; filename="{NAME}"'})
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            self.github()

    def test_download_incomplete(self):
        self.transport.set(DOWNLOAD, ASSET[:-1])
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.github()

    def test_download_requires_login(self):
        for status in (401, 403, 404):
            with self.subTest(status=status):
                self.transport.set(DOWNLOAD, b"", status=status)
                with self.assertRaisesRegex(ValueError, f"HTTP {status}"):
                    self.github()
        self.transport.set(DOWNLOAD, b"Sign in", final="https://github.com/login")
        with self.assertRaisesRegex(ValueError, "Final APK filename mismatch"):
            self.github()

    def test_wrong_signer_after_download(self):
        def wrong_cert(path):
            return {**self.inspect(path), "signingCertificateSha256": "n" * 64}

        with self.assertRaisesRegex(ValueError, "signingCertificateSha256 mismatch"):
            self.github(wrong_cert)

    def test_diagnostic_asset_rejected(self):
        self.release["assets"].append({"name": "diagnostic.apk"})
        self.transport.set(GITHUB_RELEASE, self.release)
        with self.assertRaisesRegex(ValueError, "verified APK inventory"):
            self.github()

    def test_readback_checks_alternate_without_changing_arm64_update_feed(self):
        alternate = self.prepare_alternate()
        result = self.public()
        self.assertEqual(result["githubArchitectureApks"]["x86"]["sha256"], alternate["apkSha256"])
        self.assertEqual(result["updateFeed"]["apkUrl"], DOWNLOAD)
        self.assertEqual(len(self.checked_apks), 3)
        for page in result["websitePages"]:
            self.assertIn(alternate["downloadUrl"], page["downloads"])

    def test_missing_github_asset_and_missing_locale_link_are_rejected(self):
        self.prepare_alternate()
        self.release["assets"].pop()
        self.transport.set(GITHUB_RELEASE, self.release)
        with self.assertRaisesRegex(ValueError, "verified APK inventory"):
            self.github()
        self.prepare_alternate()
        self.transport.set(EN, website(self.manifest, locale="en", show_alternates=False))
        with self.assertRaisesRegex(ValueError, "Unexpected APK, notes, or source link"):
            self.public()

    def test_alternate_uses_same_release_and_shared_signing_identity(self):
        alternate = self.prepare_alternate()

        def wrong_cert(path, *, abi=None):
            actual = self.inspect(path, abi=abi)
            if abi is not None:
                actual["signingCertificateSha256"] = "0" * 64
            return actual

        with self.assertRaisesRegex(ValueError, "signingCertificateSha256 mismatch"):
            self.github(wrong_cert)
        alternate["downloadUrl"] = alternate["downloadUrl"].replace(TAG, "other-tag")
        with self.assertRaisesRegex(ValueError, "Alternate APK identity"):
            self.github()

    def test_update_feed_different_apk(self):
        for changed in (
                {"apkUrl": MIRROR}, {"apkUrl": "https://other.invalid/old.apk"}, {"versionCode": 73849},
                {"releaseChannel": "test"}, {"packageName": "app.wegram.android"},
                {"signingCertificateSha256": "0" * 64}, {"abi": "x86_64"}, {"schemaVersion": True}):
            with self.subTest(changed=changed):
                self.set_feed(**changed)
                with self.assertRaisesRegex(ValueError, "does not match the verified GitHub release"):
                    self.public()

    def test_update_feed_cannot_cache_or_redirect(self):
        for headers in ({}, {**FEED_HEADERS, "Cache-Control": "public, max-age=600"}):
            with self.subTest(headers=headers):
                self.set_feed(headers=headers)
                with self.assertRaisesRegex(ValueError, "Cache-Control: no-store"):
                    self.public()
        self.set_feed(final="https://wegram.cc/latest/android.json")
        with self.assertRaisesRegex(ValueError, "update feed redirected"):
            self.public()

    def test_github_stage_does_not_need_the_website_update_feed(self):
        self.transport.set(FEED, b"", status=404)
        self.assertEqual(self.github()["githubApk"]["sha256"], self.manifest["apkSha256"])
        self.assertNotIn(FEED, self.transport.requests)

    def test_update_feed_rejects_an_apk_the_client_cannot_download(self):
        self.manifest["apkSize"] = 256 * 1024 * 1024 + 1
        with self.assertRaisesRegex(ValueError, "updater's download size limit"):
            verify_update_feed(FEED, self.manifest, self.transport)
        self.assertNotIn(FEED, self.transport.requests)


if __name__ == "__main__":
    unittest.main()
