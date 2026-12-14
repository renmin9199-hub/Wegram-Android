"""Read-only verification of Wegram GitHub, website, and public APK endpoints."""

import contextlib
import hashlib
import io
import json
import re
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from email.message import Message
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from release_common import check_architecture_downloads, format_release_notes


APK_FIELDS = (
    "apkFileName", "apkSize", "apkSha256", "signingCertificateSha256", "packageName",
    "versionName", "versionCode", "minSdk", "targetSdk", "abi", "diagnosticEnabled",
)
RELEASE_TAG = re.compile(r"v[0-9]+(?:\.[0-9]+)+-beta\.([0-9]+)")
GITHUB_DOWNLOAD_HOSTS = {
    "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
    "github-releases.githubusercontent.com",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def https_url(value):
    require(isinstance(value, str) and value, "Expected a nonempty HTTPS endpoint")
    parsed = urlsplit(value)
    require(parsed.scheme == "https" and parsed.hostname and parsed.port in (None, 443)
            and not parsed.username and not parsed.password and not parsed.fragment,
            "Only anonymous HTTPS endpoints are supported")
    return parsed


def safe_url(value):
    parsed = urlsplit(value)
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))


class HttpsRedirects(HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        https_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@dataclass
class Response:
    url: str
    headers: object
    body: bytes = b""
    status: int = 200


class HttpTransport:
    """Anonymous network reads with a bounded body, deadline, and retry budget."""

    def __init__(self):
        self.opener = build_opener(HttpsRedirects())

    def get(self, url, *, limit, output=None, missing_ok=False):
        https_url(url)
        request = Request(url, headers={
            "User-Agent": "Wegram-Release-Verification/1.0",
            "Accept-Encoding": "identity",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        })
        for attempt in range(3):
            try:
                with self.opener.open(request, timeout=30) as reply:
                    https_url(reply.url)
                    require(reply.status == 200, f"Expected HTTP 200 from {safe_url(url)}")
                    size_header = reply.headers.get("Content-Length")
                    if size_header is not None:
                        require(size_header.isdecimal() and int(size_header) <= limit,
                                f"Oversize or invalid HTTP content from {safe_url(url)}")
                    size = 0
                    deadline = time.monotonic() + 180
                    with (io.BytesIO() if output is None else output.open("wb")) as destination:
                        while chunk := reply.read1(1024 * 1024):
                            size += len(chunk)
                            require(size <= limit, f"Oversize download from {safe_url(url)}")
                            require(time.monotonic() <= deadline, f"Download deadline exceeded from {safe_url(url)}")
                            destination.write(chunk)
                        body = destination.getvalue() if output is None else b""
                    require(size_header is None or size == int(size_header), f"Incomplete HTTPS response from {safe_url(url)}")
                    return Response(reply.url, reply.headers, body)
            except HTTPError as error:
                with contextlib.closing(error):
                    if error.code == 404 and missing_ok:
                        return Response(url, error.headers, status=404)
                    if error.code not in (408, 429, 500, 502, 503, 504) or attempt == 2:
                        raise ValueError(f"HTTP {error.code} from {safe_url(url)}") from None
            except (OSError, HTTPException) as error:
                if attempt == 2:
                    raise ValueError(f"Network read failed for {safe_url(url)}: {error.reason if isinstance(error, URLError) else type(error).__name__}") from None
            time.sleep(2 ** attempt)
        raise AssertionError("Unreachable network retry state")


def read_json(transport, url, *, missing_ok=False, limit=16 * 1024 * 1024):
    response = transport.get(url, limit=limit, missing_ok=missing_ok)
    if response.status == 404 and missing_ok:
        return None
    require(response.status == 200, f"Expected HTTP 200 from {safe_url(url)}")
    try:
        return json.loads(response.body)
    except (ValueError, UnicodeError) as error:
        raise ValueError(f"Expected valid JSON at {safe_url(url)}") from error


def repository_paths(config):
    repository = config.get("repository")
    require(isinstance(repository, str) and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository),
            "Set repository to the GitHub owner/name")
    return repository, f"https://api.github.com/repos/{repository}", f"https://github.com/{repository}"


def public_catalog(api, transport):
    versions = []
    for page in range(1, 51):
        batch = read_json(transport, f"{api}/releases?per_page=100&page={page}")
        require(isinstance(batch, list), "GitHub release listing is malformed")
        for release in batch:
            if release.get("draft") is not False:
                continue
            tag = RELEASE_TAG.fullmatch(release.get("tag_name", ""))
            if tag:
                versions.append(int(tag[1]))
            elif any(asset.get("name", "").lower().endswith(".apk") for asset in release.get("assets", [])):
                raise ValueError("A public APK uses an unrecognized GitHub release tag")
        if len(batch) < 100:
            require(len(versions) == len(set(versions)), "Duplicate public release versionCode")
            return versions
    raise ValueError("GitHub release listing exceeded its pagination limit")


def resolve_tag(transport, api, tag):
    ref = read_json(transport, f"{api}/git/ref/tags/{quote(tag, safe='')}", missing_ok=True)
    if ref is None:
        return None
    require(ref.get("ref") == f"refs/tags/{tag}", "GitHub returned a different tag ref")
    record = ref.get("object", {})
    seen = set()
    while record.get("type") == "tag":
        sha = record.get("sha", "")
        require(re.fullmatch(r"[0-9a-f]{40}", sha) and sha not in seen and len(seen) < 8,
                "GitHub translated an invalid annotated tag chain")
        seen.add(sha)
        target = read_json(transport, f"{api}/git/tags/{sha}")
        require(target.get("sha") == sha, "GitHub annotated tag identity mismatch")
        record = target.get("object", {})
    require(record.get("type") == "commit" and re.fullmatch(r"[0-9a-f]{40}", record.get("sha", "")),
            "GitHub release tag does not resolve to a commit")
    return record["sha"]


def release_urls(manifest, config):
    repository, api, web = repository_paths(config)
    tag = manifest["releaseTag"]
    build = manifest["versionCode"]
    require(manifest["releaseChannel"] == "public-beta" and manifest["diagnosticEnabled"] is False
            and isinstance(build, int) and not isinstance(build, bool)
            and tag == f"v{manifest['versionName']}-beta.{build}", "Expected a standard public Beta release manifest")
    download = f"{web}/releases/download/{tag}/{manifest['apkFileName']}"
    source = f"{web}/tree/{manifest['gitCommit']}"
    require(manifest["downloadUrl"] == download and manifest["sourceUrl"] == source,
            "Public manifest requires the exact GitHub asset and immutable source commit URL")
    check_architecture_downloads(manifest)
    return repository, api, f"{web}/releases/tag/{tag}"


def verify_github_source(manifest, repository, api, transport):
    sha = manifest["gitCommit"]
    main = read_json(transport, f"{api}/git/ref/heads/main")
    require(main.get("ref") == "refs/heads/main" and main.get("object", {}).get("type") == "commit"
            and main["object"].get("sha") == sha,
            "GitHub main does not point to the exact locked build commit")
    commit = read_json(transport, f"{api}/git/commits/{sha}")
    require(commit.get("sha") == sha and commit.get("tree", {}).get("sha") == manifest["gitTree"],
            "GitHub source commit or Git tree does not match the build")
    url = f"https://raw.githubusercontent.com/{repository}/{sha}/WEGRAM_SOURCE_MANIFEST.json"
    source = transport.get(url, limit=32 * 1024 * 1024)
    require(source.status == 200 and https_url(source.url).hostname == "raw.githubusercontent.com"
            and hashlib.sha256(source.body).hexdigest() == manifest["sourceManifestSha256"],
            "GitHub source manifest content hash does not match the build")


def verify_preflight(manifest, *, config, transport=None):
    """Verify version monotonicity, fresh release identity, and the exact pushed source."""
    transport = transport or HttpTransport()
    repository, api, _ = release_urls(manifest, config)
    require(manifest["releaseTime"] is None, "An unpublished manifest must leave releaseTime unset")
    versions = public_catalog(api, transport)
    latest = max(versions, default=0)
    require(manifest["versionCode"] > latest, f"Public versionCode must increase beyond {latest}")
    require(resolve_tag(transport, api, manifest["releaseTag"]) is None,
            "Refusing to reuse a preexisting release tag")
    url = f"{api}/releases/tags/{quote(manifest['releaseTag'], safe='')}"
    require(read_json(transport, url, missing_ok=True) is None, "Refusing to replace a published release")
    verify_github_source(manifest, repository, api, transport)
    return {"priorPublicVersionCode": latest, "targetTagAvailable": True, "githubSourceVerified": True,
            "githubMainCommit": manifest["gitCommit"]}


def download_apk(url, manifest, inspect_apk, transport, *, github=False, architecture=None):
    https_url(url)
    with tempfile.TemporaryDirectory(prefix="wegram-verified-download-") as directory:
        apk = Path(directory) / manifest["apkFileName"]
        reply = transport.get(url, limit=manifest["apkSize"], output=apk)
        final = https_url(reply.url)
        require(reply.status == 200 and (not github or final.hostname in GITHUB_DOWNLOAD_HOSTS),
                f"Unexpected APK delivery endpoint from {safe_url(url)}")
        disposition = Message()
        disposition["Content-Disposition"] = reply.headers.get("Content-Disposition", "")
        filename = disposition.get_filename() or unquote(final.path.rsplit("/", 1)[-1])
        require(filename == manifest["apkFileName"], f"Final APK filename mismatch from {safe_url(url)}")
        require(apk.stat().st_size == manifest["apkSize"], f"Incomplete or different APK at {safe_url(url)}")
        with apk.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        require(digest == manifest["apkSha256"], f"Downloaded APK SHA-256 mismatch at {safe_url(url)}")
        inspected = inspect_apk(apk) if architecture is None else inspect_apk(apk, abi=architecture)
        for field in APK_FIELDS:
            require(inspected.get(field) == manifest[field], f"Downloaded APK {field} mismatch at {safe_url(url)}")
    return {"url": safe_url(url), "finalUrl": safe_url(reply.url), "sha256": digest, "byteSize": manifest["apkSize"]}


def verify_github(manifest, *, config, inspect_apk, transport=None):
    """Verify an uploaded GitHub release and every public APK before website sync."""
    transport = transport or HttpTransport()
    repository, api, release_web = release_urls(manifest, config)
    tag = manifest["releaseTag"]
    release = read_json(transport, f"{api}/releases/tags/{quote(tag, safe='')}")
    require(release.get("tag_name") == tag and release.get("html_url") == release_web
            and release.get("draft") is False and release.get("prerelease") is True,
            "GitHub is not serving the expected public beta release")
    when = release.get("published_at")
    require(isinstance(when, str) and when and datetime.fromisoformat(when) >= datetime.fromisoformat(manifest["buildTime"])
            and (manifest["releaseTime"] is None or datetime.fromisoformat(when) == datetime.fromisoformat(manifest["releaseTime"])),
            "GitHub publication time differs from the manifest")
    require(resolve_tag(transport, api, tag) == manifest["gitCommit"], "GitHub release tag points to the wrong commit")
    verify_github_source(manifest, repository, api, transport)

    body = (release.get("body") or "").replace("\r\n", "\n").strip()
    require(release.get("name") == manifest["releaseTitle"] and body == format_release_notes(manifest).strip(),
            "GitHub release title or notes do not match the generated release metadata")
    alternates = manifest.get("architectureDownloads", ())
    packages = [manifest, *({**manifest, **alternate} for alternate in alternates)]
    apks = [asset for asset in release.get("assets", []) if asset.get("name", "").lower().endswith(".apk")]
    by_name = {asset["name"]: asset for asset in apks}
    require(len(apks) == len(by_name) == len(packages)
            and set(by_name) == {package["apkFileName"] for package in packages},
            "GitHub release APK assets differ from the verified APK inventory")
    for package in packages:
        asset = by_name[package["apkFileName"]]
        require(asset.get("state") == "uploaded"
                and asset.get("browser_download_url") == package["downloadUrl"] and asset.get("size") == package["apkSize"]
                and asset.get("digest") == "sha256:" + package["apkSha256"],
                f"GitHub APK asset identity, size or digest mismatch for {package['apkFileName']}")
    result = {"publishedAt": when, "releaseUrl": release_web, "githubTagCommit": manifest["gitCommit"],
              "githubMainCommit": manifest["gitCommit"],
              "githubApk": download_apk(manifest["downloadUrl"], manifest, inspect_apk, transport, github=True)}
    if alternates:
        result["githubArchitectureApks"] = {
            package["abi"]: download_apk(package["downloadUrl"], package, inspect_apk, transport,
                                         github=True, architecture=package["abi"])
            for package in packages[1:]
        }
    return result


class ReleasePage(HTMLParser):
    """Collect release metadata and the text of its matching visible indicators."""

    fields = {"wegram-release", "apk-version", "apk-filename", "apk-size", "apk-checksum",
              "apk-signing-certificate", "apk-min-sdk", "apk-abi", "apk-release-notes"}
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
            "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.data = {}
        self.attrs = {}
        self.active = []
        self.links = []
        self.lang = None
        self.download_section = False

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        key = attributes.get("id")
        if key in self.fields:
            require(key not in self.data, f"Duplicate release metadata element {key}")
            self.data[key] = []
            self.attrs[key] = attributes
        if key == "download":
            require(not self.download_section, "Duplicate website download target")
            self.download_section = True
        if tag == "html":
            self.lang = attributes.get("lang", "").split("-", 1)[0].lower()
        if tag == "a" and "href" in attributes:
            self.links.append((attributes["href"], "data-wegram-download" in attributes))
        if tag in {"br", "li", "p", "div"}:
            self.handle_data(" ")
        if tag not in self.void:
            self.active.append((tag, key))

    def handle_data(self, value):
        for _, key in self.active:
            if key in self.data:
                self.data[key].append(value)

    def handle_endtag(self, tag):
        for index in range(len(self.active) - 1, -1, -1):
            if self.active[index][0] == tag:
                del self.active[index:]
                if tag in {"li", "p", "div"}:
                    self.handle_data(" ")
                break

    def value(self, key):
        return "".join(self.data.get(key, ())).strip()

    def is_visible(self, key):
        attributes = self.attrs.get(key, {})
        return key in self.attrs and "hidden" not in attributes and attributes.get("aria-hidden") != "true"


def verify_website(url, manifest, transport, allowed_downloads, release_web, website_hosts):
    reply = transport.get(url, limit=4 * 1024 * 1024)
    require(https_url(reply.url).hostname in website_hosts, f"Website redirected outside its inventory at {safe_url(url)}")
    page = ReleasePage()
    page.feed(reply.body.decode("utf-8"))
    metadata = page.value("wegram-release")
    require(reply.status == 200 and page.download_section and metadata
            and page.attrs["wegram-release"].get("type") == "application/json",
            f"Missing generated release metadata at {safe_url(url)}")
    require(json.loads(metadata) == manifest, f"Stale or changed website release metadata at {safe_url(url)}")
    locale = "en" if urlsplit(url).path.strip("/").split("/", 1)[0] in {"", "en"} else "zh"
    require(page.lang == locale, f"Website redirected to the wrong language at {safe_url(url)}")
    version = page.value("apk-version")
    size = page.value("apk-size")
    size_bytes = rf"(?<![0-9,])(?:{manifest['apkSize']}|{manifest['apkSize']:,})(?![0-9,])"
    minimum_sdk = rf"\b{manifest['minSdk']}\b"
    require(manifest["versionName"] in version and re.search(rf"\b{manifest['versionCode']}\b", version)
            and page.value("apk-filename") == manifest["apkFileName"]
            and page.attrs.get("apk-size", {}).get("data-bytes") == str(manifest["apkSize"]) and re.search(size_bytes, size)
            and page.value("apk-checksum") == manifest["apkSha256"]
            and page.value("apk-signing-certificate") == manifest["signingCertificateSha256"]
            and page.attrs.get("apk-min-sdk", {}).get("data-sdk") == str(manifest["minSdk"])
            and re.search(minimum_sdk, page.value("apk-min-sdk")) and manifest["abi"] in page.value("apk-abi")
            and page.value("apk-release-notes").split() == manifest["releaseNotes"][locale].split()
            and all(page.is_visible(key) for key in page.fields - {"wegram-release"}),
            f"Visible release details differ at {safe_url(url)}")
    links = {urljoin(reply.url, link) for link, _ in page.links}
    marked = {urljoin(reply.url, link) for link, is_download in page.links if is_download}
    required_downloads = {manifest["downloadUrl"], *(item["downloadUrl"] for item in manifest.get("architectureDownloads", ()))}
    allowed_downloads = allowed_downloads | required_downloads
    downloads = {link for link in links if urlsplit(link).path.lower().endswith(".apk") or link in allowed_downloads} | marked
    require(required_downloads <= marked and downloads <= allowed_downloads
            and release_web in links and manifest["sourceUrl"] in links,
            f"Unexpected APK, notes, or source link at {safe_url(url)}")
    return {"url": safe_url(url), "finalUrl": safe_url(reply.url), "downloads": sorted(downloads)}


def verify_update_feed(url, manifest, transport):
    require(0 < manifest["apkSize"] <= 256 * 1024 * 1024,
            "The verified APK exceeds the Android updater's download size limit")
    reply = transport.get(url, limit=16 * 1024)
    require(reply.status == 200 and reply.url == url, "Application update feed redirected or did not return HTTP 200")
    content_type = reply.headers.get("Content-Type", "").partition(";")[0].strip().lower()
    cache_control = {value.strip().lower() for value in reply.headers.get("Cache-Control", "").split(",")}
    require(content_type == "application/json" and "no-store" in cache_control,
            "Application update feed must serve application/json with Cache-Control: no-store")
    try:
        document = json.loads(reply.body)
    except (ValueError, UnicodeError) as error:
        raise ValueError("Application update feed is not valid JSON") from error
    expected = {
        "schemaVersion": 1,
        "releaseChannel": manifest["releaseChannel"],
        "packageName": manifest["packageName"],
        "versionName": manifest["versionName"],
        "versionCode": manifest["versionCode"],
        "abi": manifest["abi"],
        "sizeBytes": manifest["apkSize"],
        "sha256": manifest["apkSha256"],
        "signingCertificateSha256": manifest["signingCertificateSha256"],
        "apkUrl": manifest["downloadUrl"],
    }
    require(isinstance(document, dict) and document == expected
            and all(type(document[key]) is int for key in ("schemaVersion", "versionCode", "sizeBytes")),
            "Application update feed does not match the verified GitHub release")
    return {"url": safe_url(url), "apkUrl": expected["apkUrl"], "status": "PASS"}


def verify_public(manifest, *, config, inspect_apk, transport=None):
    """Verify the current public edition on GitHub and every inventoried public entry."""
    transport = transport or HttpTransport()
    _, api, release_web = release_urls(manifest, config)
    require(manifest["releaseTime"] is not None, "Final public verification requires verified releaseTime")
    versions = public_catalog(api, transport)
    require(versions and manifest["versionCode"] == max(versions), "Public download version is behind the newest GitHub release")
    result = verify_github(manifest, config=config, inspect_apk=inspect_apk, transport=transport)
    mirrors = [mirror["url"] for mirror in config.get("mirrors", [])]
    for mirror in mirrors:
        https_url(mirror)
    downloads = set(mirrors) | {manifest["downloadUrl"]}
    pages = config.get("websitePages")
    require(isinstance(pages, list) and len(pages) >= 2 and len(set(pages)) == len(pages),
            "Inventory the Chinese and English website pages before public verification")
    website_hosts = {https_url(page).hostname for page in pages}
    result["websitePages"] = [verify_website(page, manifest, transport, downloads, release_web, website_hosts) for page in pages]
    result["mirrors"] = [download_apk(mirror, manifest, inspect_apk, transport) for mirror in mirrors]

    feed = config.get("updateFeed")
    if feed:
        result["updateFeed"] = verify_update_feed(feed, manifest, transport)
    else:
        result["updateFeed"] = {"status": "NOT_CONFIGURED"}
    return result
