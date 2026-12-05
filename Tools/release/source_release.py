"""Generate the pre-commit catalog and lock all raw source bytes around the build."""

from concurrent.futures import ThreadPoolExecutor
from collections import deque
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat

from release_common import ABI, GIT_ID, PACKAGE, SOURCE_MANIFEST, check_notes, git, now, package_name, read_json, require, write_json


def android_version(properties, app_gradle):
    def setting(name):
        fields = re.findall(rf'^{name}\s*=\s*([^\r\n]+)$', properties, re.M)
        require(len(fields) == 1, f"Expected one Gradle property {name}.")
        return fields[0].strip()

    unified = re.search(r'(?m)^\s*defaultConfig\.versionCode\s*=\s*Integer\.parseInt\(APP_VERSION_CODE\)\s*\*\s*10\s*\+\s*(\d+)\s*$',
                        app_gradle)
    plugin_base = re.search(r'(?m)^\s*versionCode\s*=\s*Integer\.parseInt\(APP_VERSION_CODE\)\s*$', app_gradle)
    plugin_suffix = re.search(r'(?ms)^telegramApp\s*\{[^}]*?^\s*versionCodeSuffix\s*=\s*(\d)\s*$', app_gradle)
    plugin_afat = plugin_suffix if plugin_base and "apply plugin: 'org.telegram.build-app-plugin'" in app_gradle else None
    previous_afat = re.search(r'(?ms)^\s*afat \{.*?abiVersionCode\s*=\s*(\d+)', app_gradle)
    if unified is None and plugin_afat is None:
        require(previous_afat and 'defaultConfig.versionCode * 10 + variant.productFlavors.get(0).abiVersionCode' in app_gradle,
                "Unrecognized Gradle version derivation; update the release generator before continuing.")
    require(setting('APP_PACKAGE') + '.beta' == PACKAGE, "Gradle package differs from the established Wegram identity.")
    version = setting('APP_VERSION_NAME')
    build = int(setting('APP_VERSION_CODE')) * 10 + int((unified or plugin_afat or previous_afat)[1])
    require(re.fullmatch(r'\d+\.\d+\.\d+', version) and 0 < build <= 2100000000, "Invalid Gradle version.")
    return version, build


def measured_file(repo, name, mode):
    path = PurePosixPath(name)
    require(not path.is_absolute() and '..' not in path.parts and not any(':' in part for part in path.parts),
            f"Unsafe repository path: {name}")
    result = str(repo.joinpath(*path.parts))
    if os.name == 'nt':
        result = '\\\\?\\' + result
    file = Path(result)
    before = file.lstat()
    if mode == '120000' and stat.S_ISLNK(before.st_mode):
        data = os.fsencode(os.readlink(file))
        size = len(data)
        return size, hashlib.sha1(f'blob {size}\0'.encode() + data).hexdigest(), hashlib.sha256(data).hexdigest()
    require(mode in ('100644', '100755', '120000') and stat.S_ISREG(before.st_mode), f"Unexpected source mode: {name}")
    if os.name != 'nt':
        require(mode != '120000' and bool(before.st_mode & stat.S_IXUSR) == (mode == '100755'), f"Source mode changed: {name}")
    size = before.st_size
    git_hash, digest = hashlib.sha1(f'blob {size}\0'.encode()), hashlib.sha256()
    consumed = 0
    with file.open('rb') as source:
        while data := source.read(1024 * 1024):
            consumed += len(data)
            git_hash.update(data)
            digest.update(data)
        after = os.fstat(source.fileno())
    require(consumed == size and before.st_mtime_ns == after.st_mtime_ns, f"Source changed while reading: {name}")
    return size, git_hash.hexdigest(), digest.hexdigest()


def scan(repo, files):
    with ThreadPoolExecutor(max_workers=8) as pool:
        pending = deque()
        for name, mode, expected in files:
            pending.append(((name, mode, expected), pool.submit(measured_file, repo, name, mode)))
            if len(pending) == 128:
                entry, task = pending.popleft()
                yield entry, task.result()
        for entry, task in pending:
            yield entry, task.result()


def changelog_entry(version, code, notes):
    return (f"<!-- wegram-release:{code} -->\n## {version} ({code})\n\n"
            f"### English\n\n{notes['en']}\n\n### 中文\n\n{notes['zh']}\n\n")


def prepare_source(repo, executable, notes):
    check_notes(notes)
    version, code = android_version((repo / 'gradle.properties').read_text(encoding='utf-8'),
                                    (repo / 'TMessagesProj_App/build.gradle').read_text(encoding='utf-8'))
    rows = git(repo, executable, 'ls-files', '--stage', '-z').split(b'\0')
    files = []
    for row in filter(None, rows):
        attrs, path = row.split(b'\t', 1)
        mode, _, stage = attrs.decode().split()
        require(stage == '0', "Resolve the Git index before generating a source catalog.")
        name = path.decode()
        if name != SOURCE_MANIFEST:
            files.append((name, mode, None))
    require('CHANGELOG.md' in {name for name, _, _ in files}, "CHANGELOG.md must be tracked.")
    path = repo / 'CHANGELOG.md'
    log = path.read_text(encoding='utf-8')
    entry = changelog_entry(version, code, notes)
    marker = f'<!-- wegram-release:{code} -->'
    if marker in log:
        require(entry in log and log.count(marker) == 1, "Existing version notes differ. Do not rewrite an existing release entry.")
    else:
        require(log.startswith('# Changelog\n'), "Unexpected changelog format.")
        # Only the version being prepared is inserted; previous entries are retained.
        path.write_text('# Changelog\n\n' + entry + log[len('# Changelog\n'):].lstrip('\n'), encoding='utf-8', newline='\n')

    source = repo / SOURCE_MANIFEST
    legacy = read_json(source) if source.exists() else {}
    preserved = ('upstream', 'submodules', 'missing_submodules', 'omitted_test_only', 'reviewed_pattern_matches')
    new_catalog = dict(schemaVersion=2, versionName=version, versionCode=code, packageName=PACKAGE,
                       abi=ABI, artifact=package_name(version, code), releaseNotes=notes)
    new_catalog.update({key: legacy[key] for key in preserved if key in legacy})
    new_catalog['files'] = [dict(path=name, mode=mode, bytes=size, sha256=digest)
                            for (name, mode, _), (size, _, digest) in scan(repo, files)]
    write_json(source, new_catalog, compact=True)
    return {'versionName': version, 'versionCode': code, 'trackedFiles': len(files)}


def committed_source(repo, executable, commit):
    require(GIT_ID.fullmatch(commit), "Source requires a full Git commit hash.")
    tree = git(repo, executable, 'rev-parse', f'{commit}^{{tree}}').decode().strip()
    catalog_bytes = git(repo, executable, 'show', f'{commit}:{SOURCE_MANIFEST}')
    source = json.loads(catalog_bytes)
    props, app, log = [git(repo, executable, 'show', f'{commit}:{path}').decode('utf-8') for path in
                       ('gradle.properties', 'TMessagesProj_App/build.gradle', 'CHANGELOG.md')]
    version, code = android_version(props, app)
    require(source.get('schemaVersion') == 2 and source.get('versionCode') == code and source.get('versionName') == version
            and source.get('packageName') == PACKAGE and source.get('abi') == ABI
            and source.get('artifact') == package_name(version, code), "Source catalog schema or version is stale for the locked Gradle build.")
    require(not {'gitCommit', 'gitTree', 'apkSha256', 'sourceManifestSha256'} & source.keys(), "Circular source catalog metadata.")
    check_notes(source['releaseNotes'])
    require(changelog_entry(version, code, source['releaseNotes']) in log.replace('\r\n', '\n'), "Missing or stale current changelog entry.")
    return tree, hashlib.sha256(catalog_bytes).hexdigest(), source


def snapshot(repo, executable, commit):
    require(git(repo, executable, 'rev-parse', 'HEAD').decode().strip() == commit, "HEAD differs from the locked build commit.")
    require(not git(repo, executable, 'ls-files', '--others', '--exclude-standard', '-z'), "Untracked files in the build checkout.")
    require(not git(repo, executable, 'diff', '--cached', '--name-only', '-z', commit), "Git index differs from the locked build commit.")
    tree, catalog_sha, source = committed_source(repo, executable, commit)
    expected = {row['path']: row for row in source['files']}
    require(len(expected) == len(source['files']) and SOURCE_MANIFEST not in expected, "Duplicate or circular source catalog entries.")
    rows = git(repo, executable, 'ls-tree', '-r', '-z', '--full-tree', commit).split(b'\0')
    files = []
    for row in filter(None, rows):
        attrs, path = row.split(b'\t', 1)
        mode, kind, blob = attrs.decode().split()
        require(kind == 'blob', "Source catalog requires flattened blobs.")
        files.append((path.decode(), mode, blob))
    require({name for name, _, _ in files} == set(expected) | {SOURCE_MANIFEST}, "Source catalog and Git tree file lists differ.")
    total = 0
    for (name, mode, blob), (size, actual, digest) in scan(repo, files):
        require(blob == actual, f"Raw source differs from the locked Git blob: {name}")
        if name != SOURCE_MANIFEST:
            require(expected[name] == dict(path=name, mode=mode, bytes=size, sha256=digest), f"Source catalog SHA-256 or mode differs: {name}")
        total += size
    require(git(repo, executable, 'rev-parse', 'HEAD').decode().strip() == commit, "HEAD moved during source scan.")
    return dict(schemaVersion=1, gitCommit=commit, gitTree=tree, sourceManifestSha256=catalog_sha,
                inventorySha256=catalog_sha, pathsVerified=len(files), bytesVerified=total, checkedAt=now())
