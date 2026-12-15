"""Explicit, resumable GitHub writes for an already verified Wegram candidate.

This module has no automatic entry point. The caller owns the local verification,
preflight receipts, maintenance of the release lock and anonymous public readback.
"""

import json
from pathlib import Path
import re
import shlex
import subprocess

from generate_release import github_asset_inventory
from release_common import (GITHUB, REPOSITORY, check_manifest, format_release_notes,
                            read_json, require, sha256, write_json)


REMOTE = GITHUB + ".git"
MAIN = "refs/heads/main"


def candidate_assets(bundle, manifest):
    """Use the APK inventory from generate_release finalize, including older single-ABI bundles."""
    check_manifest(manifest)
    require(manifest["releaseChannel"] == "public-beta" and manifest["releaseTime"] is None,
            "Expected the original unpublished production candidate.")
    approved = github_asset_inventory(manifest)
    expected = approved["assets"]
    inventory = bundle / "github-assets.json"
    if inventory.exists():
        require(read_json(inventory) == approved,
                "GitHub attachment inventory differs from the finalized manifest.")
    for filename in ("GITHUB_RELEASE_NOTES.md", "release-notes.md"):
        notes = bundle / filename
        if notes.exists():
            require(notes.read_text(encoding="utf-8-sig").strip() == format_release_notes(manifest).strip(),
                    "Candidate notes differ from the generated release notes.")
    checksums = bundle / "SHA256SUMS.txt"
    lines = checksums.read_text(encoding="utf-8-sig").splitlines() if checksums.exists() else None
    for item in expected:
        name = item["fileName"]
        path = bundle / name
        require(path.resolve(strict=True).parent == bundle.resolve() and path.is_file()
                and path.stat().st_size == item["size"] and sha256(path) == item["sha256"],
                f"Candidate asset changed: {name}")
        # A matrix checksums file also lists APKs that have not passed runtime acceptance.
        if lines is not None:
            require([s for s in lines if s.endswith("  " + name)] == [item["sha256"] + "  " + name],
                    f"Candidate checksum differs: {name}")
    return {item["fileName"]: item for item in expected}


class _NotSent(ValueError):
    """The draft creation was rejected or the client did not send the request."""


class _GitHub:
    def __init__(self, repo, git, gh, env):
        self.repo, self.git_exe, self.gh = repo, git, gh
        self.env = {k: v for k, v in env.items()
                    if k.upper() not in ("GH_TOKEN", "GITHUB_TOKEN", "GH_DEBUG", "GIT_CURL_VERBOSE")
                    and not k.upper().startswith("GIT_TRACE")}
        self.env.update(GH_HOST="github.com", GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1",
                        GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1")

    def run(self, exe, *args, payload=None, timeout=300, missing_config=False):
        # Never echo CLI output or credential-bearing URLs on failure.
        label = f"{Path(exe).name} {args[0]}"
        try:
            result = subprocess.run([exe, *args], cwd=self.repo, env=self.env, input=payload,
                                    capture_output=True, timeout=timeout)
        except OSError:
            raise _NotSent(f"Could not start {label}") from None
        except subprocess.TimeoutExpired:
            raise ValueError(f"{label} timed out. Check the remote state before retrying.") from None
        if missing_config and result.returncode == 1 and not result.stderr and not result.stdout:
            return ""
        if result.returncode:
            rejected = re.search(rb"HTTP (?:400|401|403|404|405|413|415)\b|no such host|connection refused",
                                 result.stderr, re.I)
            error = _NotSent if rejected else ValueError
            raise error(f"{label} failed with exit {result.returncode}. Check authentication and remote state.")
        return result.stdout.decode("utf-8").strip()

    def git(self, *args, missing_config=False):
        return self.run(self.git_exe, "-c", "safe.directory=" + self.repo.as_posix(),
                        "-c", "core.longpaths=true", "-c", "http.sslBackend=openssl",
                        "-c", "credential.helper=", "-c",
                        f"credential.helper=!{shlex.quote(self.gh.as_posix())} auth git-credential",
                        "--no-optional-locks", "-C", self.repo, *args, timeout=600,
                        missing_config=missing_config)

    def api(self, suffix, method="GET", data=None):
        endpoint = "repos/" + REPOSITORY + suffix
        args = ("api", "--hostname", "github.com", endpoint, "--method", method)
        if data is None:
            return json.loads(self.run(self.gh, *args))
        return json.loads(self.run(self.gh, *args, "--input", "-", payload=json.dumps(data).encode()))

    def authorize(self):
        user = json.loads(self.run(self.gh, "api", "--hostname", "github.com", "user"))
        repo = self.api("")
        require(user["login"] == REPOSITORY.split("/")[0] and repo["full_name"] == REPOSITORY
                and repo["private"] is False and repo["default_branch"] == "main"
                and repo["permissions"]["push"] is True, "Unexpected GitHub account or repository.")
        # A literal URL is still subject to Git's per-user pushInsteadOf rules.
        rules = self.git("config", "--null", "--get-regexp", r"^url\..*\.pushinsteadof$", missing_config=True)
        require(self.git("ls-remote", "--get-url", REMOTE) == REMOTE
                and not any(REMOTE.startswith(rule.split("\n", 1)[1]) for rule in rules.split("\0") if rule),
                "Refusing rewritten Git fetch or push URL.")

    def refs(self, tag):
        ref = "refs/tags/" + tag
        output = self.git("ls-remote", "--refs", REMOTE, MAIN, ref)
        values = {name: oid for oid, name in (line.split() for line in output.splitlines())}
        return values[MAIN], values.get(ref)

    def push(self, commit, ref):
        self.git("push", "--no-follow-tags", REMOTE, commit + ":" + ref)

    def find(self, tag):
        # An authenticated list also includes unpublished drafts.
        matches = []
        for page in range(1, 51):
            batch = self.api(f"/releases?per_page=100&page={page}")
            require(isinstance(batch, list), "Malformed GitHub release inventory.")
            matches.extend(item for item in batch if item["tag_name"] == tag)
            require(len(matches) <= 1, "More than one GitHub release for the target tag.")
            if len(batch) < 100:
                return matches[0] if matches else None
        raise ValueError("GitHub release pagination exceeded the inventory bound.")

    def upload(self, tag, path):
        self.run(self.gh, "release", "upload", tag, path, "--repo", REPOSITORY, timeout=900)


def _check_release(item, metadata, assets, *, draft):
    require(type(draft) is bool and item["draft"] is draft and item["prerelease"] is True
            and all(item[key] == metadata[key] for key in ("tag_name", "target_commitish", "name"))
            and (item["body"] or "").replace("\r\n", "\n").strip() == metadata["body"].strip(),
            "Release target, title, notes or status differs from the locked candidate.")
    missing = dict(assets)
    for remote in item["assets"]:
        asset = missing.pop(remote["name"], None)
        require(asset and remote["state"] == "uploaded" and remote["size"] == asset["size"]
                and remote.get("digest") == "sha256:" + asset["sha256"],
                "Unexpected, incomplete or conflicting GitHub attachment. No assets were replaced.")
    require(draft or not missing, "Published release is incomplete, refusing to edit it.")
    return missing


def _draft(client, existing, metadata, state):
    # The list endpoint may lag behind POST. Persist intent before submitting and
    # use the numeric id returned directly by GitHub for subsequent draft reads.
    identity = {"repository": REPOSITORY, "commit": metadata["target_commitish"], "tag": metadata["tag_name"]}
    previous = read_json(state) if state.exists() else None
    if previous is not None:
        require(all(previous[k] == v for k, v in identity.items()), "Wrong GitHub draft receipt.")
        if existing is None and previous.get("id"):
            existing = client.api(f"/releases/{int(previous['id'])}")
        require(existing and previous.get("id", existing["id"]) == existing["id"],
                "Ambiguous draft creation. Check GitHub and github-draft.json before retrying.")
    if existing is None:
        write_json(state, identity)
        try:
            existing = client.api("/releases", "POST", metadata)
        except _NotSent:
            state.unlink()
            raise
    elif existing["draft"]:
        # The list can return the state before a previous upload or publication.
        # Consult the specific release before deciding whether to write again.
        release_id = int(existing["id"])
        existing = client.api(f"/releases/{release_id}")
        require(existing["id"] == release_id, "GitHub returned a different release.")
    require(type(existing["id"]) is int and existing["id"] > 0, "Missing GitHub release id.")
    if existing["draft"]:
        write_json(state, {**identity, "id": existing["id"]})
    return existing


def publish_github(*, repo, bundle, manifest, git, gh, env, state_dir, run_preflight, resume_preflight):
    """Fast-forward the locked source, then finish only missing GitHub publication steps."""
    assets = candidate_assets(bundle, manifest)
    commit, tag = manifest["gitCommit"], manifest["releaseTag"]
    metadata = {"tag_name": tag, "target_commitish": commit, "name": manifest["releaseTitle"],
                "body": format_release_notes(manifest), "prerelease": True, "draft": True, "make_latest": "false"}
    client = _GitHub(repo, git, gh, env)
    require(client.git("rev-parse", "HEAD") == commit and client.git("rev-parse", "HEAD^{tree}") == manifest["gitTree"],
            "The build checkout changed after local verification.")
    client.authorize()
    head, tagged = client.refs(tag)
    existing = client.find(tag)
    state = state_dir / "github-draft.json"
    require(tagged in (None, commit), "Existing tag points to a different commit.")
    if tagged is None:
        require(existing is None and not state.exists(), "Missing release tag for an existing GitHub release attempt.")
        if head != commit:
            # Keep the established single reviewed release commit rule. No branch,
            # working copy, unrelated history or local tags are pushed implicitly.
            require(client.git("show", "-s", "--format=%P", commit) == head,
                    "The candidate must be one release commit directly above public main.")
            client.push(commit, MAIN)
        require(client.refs(tag) == (commit, None), "Remote main or tag changed before preflight.")
        run_preflight()
        require(client.refs(tag) == (commit, None) and client.find(tag) is None,
                "Remote state changed during preflight.")
        client.push(commit, "refs/tags/" + tag)
    else:
        require(head == commit, "GitHub main no longer names the build commit.")
        if existing is None or existing["draft"]:
            resume_preflight()
    require(client.refs(tag) == (commit, commit), "GitHub main or tag moved.")
    release = _draft(client, existing, metadata, state)
    missing = _check_release(release, metadata, assets, draft=release["draft"])
    if not release["draft"]:
        return
    path = f"/releases/{release['id']}"
    for name, item in missing.items():
        apk = bundle / name
        require(client.refs(tag) == (commit, commit) and sha256(apk) == item["sha256"],
                f"Changed source or APK before uploading {name}.")
        client.upload(tag, apk)
    # Re-read by id before the sole public release write. Never replace assets.
    require(not _check_release(client.api(path), metadata, assets, draft=True),
            "GitHub has not confirmed all draft attachments yet.")
    require(client.refs(tag) == (commit, commit), "GitHub refs changed before publication.")
    published = client.api(path, "PATCH", {"draft": False, "prerelease": True, "make_latest": "false"})
    _check_release(published, metadata, assets, draft=False)
