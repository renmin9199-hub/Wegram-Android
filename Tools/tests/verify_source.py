#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline checks for the Chelp Android source patch.

Usage: python3 tests/verify_source.py /absolute/path/to/Telegram-Android

Python uses only its standard library. The native behavior check needs a local
C++ compiler (g++ by default), not Android/Gradle dependencies or network access.
It compiles the getInstance definition extracted verbatim from the supplied
repository, with only the ConnectionsManager class/constructor/destructor stubbed.
This does not compile JNI, implement a Telegram connection, or exercise Android.
"""

from __future__ import annotations

import argparse
import os
import ast
import hashlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path


class VerificationError(Exception):
    """An expected source property or executed assertion was not satisfied."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise VerificationError(message)


def mask_noncode(source: str, *, strings: bool = True) -> str:
    """Preserve offsets/newlines while hiding C++/Java comments and literals."""
    pattern = r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''

    def replace(match: re.Match[str]) -> str:
        value = match.group(0)
        if not strings and not value.startswith(("//", "/*")):
            return value
        return "".join("\n" if character == "\n" else " " for character in value)

    return re.sub(pattern, replace, source)


def closing_delimiter(masked: str, opening: int, left: str, right: str) -> int:
    require(masked[opening] == left, f"Expected {left!r} at source offset {opening}")
    depth = 0
    for position in range(opening, len(masked)):
        if masked[position] == left:
            depth += 1
        elif masked[position] == right:
            depth -= 1
            if depth == 0:
                return position
    raise VerificationError(f"Unterminated {left!r} at source offset {opening}")


def extract_definition(source: str, signature: str) -> str:
    masked = mask_noncode(source)
    matches = list(re.finditer(signature, masked))
    require(len(matches) == 1, f"Expected one function matching {signature!r}; found {len(matches)}")
    match = matches[0]
    opening = masked.find("{", match.end())
    require(opening != -1, "Function body is missing")
    closing = closing_delimiter(masked, opening, "{", "}")
    return source[match.start():closing + 1]


def split_arguments(arguments: str) -> list[str]:
    masked = mask_noncode(arguments)
    starts = [0]
    depth = 0
    for index, character in enumerate(masked):
        if character in "([{":
            depth += 1
        elif character in ")]}":
            depth -= 1
        elif character == "," and depth == 0:
            starts.append(index + 1)
    return [arguments[start:(starts[i + 1] - 1 if i + 1 < len(starts) else len(arguments))].strip()
            for i, start in enumerate(starts)]


def calls(source: str, expression: str):
    masked = mask_noncode(source)
    for match in re.finditer(expression + r"\s*\(", masked):
        opening = masked.find("(", match.start(), match.end())
        closing = closing_delimiter(masked, opening, "(", ")")
        yield match, split_arguments(source[opening + 1:closing])


def read(repo: Path, relative: str) -> str:
    return (repo / relative).read_text(encoding="utf-8")


def run(command: list[str], *, cwd: Path, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(command, cwd=cwd, text=True, capture_output=True,
                              timeout=timeout, check=False)
    except subprocess.TimeoutExpired as error:
        raise VerificationError(f"Timed out after {timeout}s: {' '.join(command)}") from error


JAVA_USER_CONFIG = "TMessagesProj/src/main/java/org/telegram/messenger/UserConfig.java"
NATIVE_DEFINES = "TMessagesProj/jni/tgnet/Defines.h"
NATIVE_FACTORY = "TMessagesProj/jni/tgnet/ConnectionsManager.cpp"
NOTIFICATIONS = "TMessagesProj/src/main/java/org/telegram/messenger/NotificationsController.java"


def integer_constant(expression: str, known: dict[str, int]) -> int:
    """Evaluate only integer literals, known names, +/-; never execute source."""
    node = ast.parse(expression.strip(), mode="eval").body

    def evaluate(value: ast.AST) -> int:
        if isinstance(value, ast.Constant) and type(value.value) is int:
            return value.value
        if isinstance(value, ast.Name) and value.id in known:
            return known[value.id]
        if isinstance(value, ast.BinOp) and isinstance(value.op, (ast.Add, ast.Sub)):
            left, right = evaluate(value.left), evaluate(value.right)
            return left + right if isinstance(value.op, ast.Add) else left - right
        raise VerificationError(f"Unsupported constant expression: {expression!r}")

    return evaluate(node)


def account_constants(repo: Path) -> tuple[dict[str, int], str]:
    source = mask_noncode(read(repo, JAVA_USER_CONFIG))
    expressions = dict(re.findall(r"\bint\s+(MAX_ACCOUNT(?:_DEFAULT)?_COUNT)\s*=\s*([^;]+);", source))
    require(set(expressions) == {"MAX_ACCOUNT_COUNT", "MAX_ACCOUNT_DEFAULT_COUNT"},
            "Both Java account-capacity constants must exist")
    values: dict[str, int] = {}
    for name in ("MAX_ACCOUNT_COUNT", "MAX_ACCOUNT_DEFAULT_COUNT"):
        values[name] = integer_constant(expressions[name], values)
    defines = mask_noncode(read(repo, NATIVE_DEFINES))
    macros = re.findall(r"(?m)^\s*#define\s+MAX_ACCOUNT_COUNT\s+(\d+)\s*$", defines)
    require(len(macros) == 1, "Expected one integer native MAX_ACCOUNT_COUNT definition")
    values["NATIVE_MAX_ACCOUNT_COUNT"] = int(macros[0])
    # The extracted literal macro is the same value used by the native harness.
    return values, "#define MAX_ACCOUNT_COUNT " + macros[0]


def verify_capacity(repo: Path) -> str:
    values, _ = account_constants(repo)
    require(set(values.values()) == {10}, f"Expected matching ten-slot capacities: {values}")
    config = read(repo, JAVA_USER_CONFIG)
    method = extract_definition(config, r"public\s+static\s+int\s+getMaxAccountCount\s*\(\s*\)")
    body = mask_noncode(method[method.index("{") + 1:method.rindex("}")])
    require(re.fullmatch(r"\s*return\s+MAX_ACCOUNT_COUNT\s*;\s*", body) is not None,
            "getMaxAccountCount must return the configured client capacity")
    require(re.search(r"new\s+UserConfig\s*\[\s*UserConfig\.MAX_ACCOUNT_COUNT\s*\]", config) is not None,
            "UserConfig singleton array does not use the account capacity")
    manager = read(repo, "TMessagesProj/src/main/java/org/telegram/tgnet/ConnectionsManager.java")
    require(re.search(r"new\s+ConnectionsManager\s*\[\s*UserConfig\.MAX_ACCOUNT_COUNT\s*\]", manager) is not None,
            "Java ConnectionsManager singleton array does not use the account capacity")

    checked = []
    for activity in ("MainTabsActivity", "UserInfoActivity", "LogoutActivity"):
        source = mask_noncode(read(repo, f"TMessagesProj/src/main/java/org/telegram/ui/{activity}.java"))
        patterns = {
            "add-account visibility": r"UserConfig\.getActivatedAccountsCount\(\)\s*<\s*UserConfig\.MAX_ACCOUNT_COUNT",
            "full free-slot scan": r"for\s*\(\s*int\s+a\s*=\s*UserConfig\.MAX_ACCOUNT_COUNT\s*-\s*1\s*;\s*a\s*>=\s*0\s*;\s*a--\s*\)",
            "inactive-slot count": r"if\s*\(\s*!UserConfig\.getInstance\(a\)\.isClientActivated\(\)\s*\)\s*\{\s*freeAccounts\+\+\s*;",
            "capacity-difference adjustment": r"freeAccounts\s*-=\s*\(\s*UserConfig\.MAX_ACCOUNT_COUNT\s*-\s*UserConfig\.MAX_ACCOUNT_DEFAULT_COUNT\s*\)\s*;",
            "available-slot gate": r"if\s*\(\s*freeAccounts\s*>\s*0\s*&&\s*availableAccount\s*!=\s*null\s*\)",
            "selected-slot login": r"new\s+LoginActivity\s*\(\s*availableAccount\s*\)",
        }
        for description, pattern in patterns.items():
            require(re.search(pattern, source) is not None, f"{activity}: missing {description}")
        checked.append(activity)
    deduction = values["MAX_ACCOUNT_COUNT"] - values["MAX_ACCOUNT_DEFAULT_COUNT"]
    require(deduction == 0, "The non-Premium branch still removes usable account slots")
    return ("STATIC: Java max/default and native max = 10; singleton arrays use that constant; "
            f"{len(checked)} add-account paths scan 0..9 and subtract 10 - 10 = {deduction}. "
            "These are source/arithmetic checks, not executed Android login tests.")


NATIVE_HARNESS_PREFIX = r"""
#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <set>
#include <thread>
#include <vector>

static std::array<std::atomic<int>, MAX_ACCOUNT_COUNT> constructions{};
class ConnectionsManager {
public:
    explicit ConnectionsManager(int32_t account) : slot(account) {
        if (account >= 0 && account < MAX_ACCOUNT_COUNT) {
            constructions[account].fetch_add(1, std::memory_order_relaxed);
        }
        // Increase overlap of first accesses without replacing factory logic.
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    ~ConnectionsManager() = default;
    static ConnectionsManager& getInstance(int32_t instanceNum);
    const int32_t slot;
};
"""


NATIVE_HARNESS_SUFFIX = r"""
int main(int argc, char** argv) {
#ifdef _WIN32
    // Intentional abort cases must not open a Windows runtime-error dialog.
    _set_abort_behavior(0, _WRITE_ABORT_MSG | _CALL_REPORTFAULT);
#endif
    if (argc == 2) {
        // A returning factory is a failure for the invalid-slot subprocesses.
        (void) ConnectionsManager::getInstance(static_cast<int32_t>(std::strtol(argv[1], nullptr, 10)));
        return 0;
    }
    constexpr int workers = 24;
    constexpr int rounds = 500;
    std::array<std::array<ConnectionsManager*, MAX_ACCOUNT_COUNT>, workers> observed{};
    std::atomic<int> ready{0};
    std::atomic<int> errors{0};
    std::atomic<bool> start{false};
    std::vector<std::thread> threads;
    for (int worker = 0; worker < workers; ++worker) {
        threads.emplace_back([&, worker]() {
            ready.fetch_add(1);
            while (!start.load()) std::this_thread::yield();
            for (int round = 0; round < rounds; ++round) {
                for (int offset = 0; offset < MAX_ACCOUNT_COUNT; ++offset) {
                    const int account = (worker + round + offset) % MAX_ACCOUNT_COUNT;
                    auto* instance = &ConnectionsManager::getInstance(account);
                    auto*& prior = observed[worker][account];
                    if (instance->slot != account || (prior != nullptr && prior != instance)) {
                        errors.fetch_add(1);
                    }
                    prior = instance;
                }
            }
        });
    }
    while (ready.load() != workers) std::this_thread::yield();
    start.store(true);
    for (auto& thread : threads) thread.join();
    std::set<const ConnectionsManager*> distinct;
    for (int account = 0; account < MAX_ACCOUNT_COUNT; ++account) {
        auto* first = observed[0][account];
        distinct.insert(first);
        if (first == nullptr || constructions[account].load() != 1) ++errors;
        for (int worker = 1; worker < workers; ++worker) {
            if (observed[worker][account] != first) ++errors;
        }
        for (int repeat = 0; repeat < 100; ++repeat) {
            if (&ConnectionsManager::getInstance(account) != first) ++errors;
        }
    }
    if (distinct.size() != MAX_ACCOUNT_COUNT) ++errors;
    if (errors.load() != 0) {
        std::fprintf(stderr, "factory assertions failed: %d\n", errors.load());
        return 1;
    }
    std::printf("10 distinct stable instances; 24 concurrent first-access workers; "
                "120000 threaded accesses; exactly one construction per slot\n");
    return 0;
}
"""


def verify_native_factory(repo: Path, compiler: str) -> str:
    compiler_path = shutil.which(compiler)
    require(compiler_path is not None, f"C++ compiler is required but missing: {compiler}")
    _, macro = account_constants(repo)
    source = read(repo, NATIVE_FACTORY)
    definition = extract_definition(source, r"ConnectionsManager\s*&\s*ConnectionsManager::getInstance\s*\(\s*int32_t\s+instanceNum\s*\)")
    code = mask_noncode(definition)
    cases = re.findall(r"\bcase\s+(\d+)\s*:", code)
    require(Counter(map(int, cases)) == Counter(range(10)), "Native factory must explicitly cover slots 0..9 exactly once")
    require(re.search(r"static_assert\s*\(\s*MAX_ACCOUNT_COUNT\s*==\s*10\s*,", code) is not None,
            "Native factory must guard the ten-slot switch against a capacity mismatch")
    require(re.search(r"\bdefault\s*:\s*std::abort\s*\(\s*\)\s*;", code) is not None,
            "Invalid native slots must abort rather than share a valid account's instance")

    # Disable core dumps for intentional SIGABRT cases, including their children.
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except ImportError:
        pass

    with tempfile.TemporaryDirectory(prefix="native-factory-") as folder:
        temporary = Path(folder)
        harness = temporary / "factory.cpp"
        executable = temporary / ("factory.exe" if os.name == "nt" else "factory")
        harness.write_text(macro + "\n" + textwrap.dedent(NATIVE_HARNESS_PREFIX) + "\n"
                           + definition + "\n" + textwrap.dedent(NATIVE_HARNESS_SUFFIX), encoding="utf-8")
        compile_result = run([compiler_path, "-std=c++17", "-pthread", "-Wall", "-Wextra", "-Werror",
                              str(harness), *(["-static"] if os.name == "nt" else []), "-o", str(executable)],
                             cwd=temporary, timeout=300)
        require(compile_result.returncode == 0,
                f"Extracted factory did not compile:\n{compile_result.stdout}{compile_result.stderr}")
        behavior = run([str(executable)], cwd=temporary)
        require(behavior.returncode == 0,
                f"Native factory behavior failed (exit {behavior.returncode}):\n{behavior.stdout}{behavior.stderr}")
        signals = []
        for invalid in (-1, 10):
            result = run([str(executable), str(invalid)], cwd=temporary, timeout=10)
            expected_exit = 3 if os.name == "nt" else -signal.SIGABRT
            require(result.returncode == expected_exit,
                    f"Invalid slot {invalid} must abort (expected exit {expected_exit}); got exit {result.returncode}")
            signals.append(f"{invalid}: abort exit {result.returncode}")
    return ("EXECUTED actual extracted getInstance: " + behavior.stdout.strip() + "; "
            + ", ".join(signals) + ". Extracted factory SHA-256: "
            + hashlib.sha256(definition.encode("utf-8")).hexdigest()
            + ". Constructor/destructor stubbed; no JNI/network compiled.")


def verify_notification_tags(repo: Path) -> str:
    source = read(repo, NOTIFICATIONS)
    without_comments = mask_noncode(source, strings=False)
    account_tags = dict(re.findall(r'\b(\w+)\s*=\s*"([^"\n]+)"\s*\+\s*currentAccount\s*;', without_comments))
    categories: dict[str, set[str]] = {"summary": set(), "dialog": set()}
    counts: Counter[str] = Counter()
    for match, arguments in calls(source, r"notificationManager\.(notify|cancel)"):
        operation = match.group(1)
        expected = 3 if operation == "notify" else 2
        require(len(arguments) == expected,
                f"Notification {operation} lacks a tag at line {source.count(chr(10), 0, match.start()) + 1}")
        tag, identifier = arguments[:2]
        if tag == '"wallet_tonconnect"':
            require(identifier == "currentAccount", "Wallet notifications must retain their account ID")
            counts["wallet"] += 1
            continue
        require(tag in account_tags, f"Notification {operation} tag is not derived from currentAccount: {tag}")
        category = "summary" if identifier == "notificationId" else "dialog"
        categories[category].add(tag)
        counts[category] += 1
    for category in categories:
        require(len(categories[category]) == 1, f"Expected one consistent {category} notification tag")
    summary = next(iter(categories["summary"]))
    dialog = next(iter(categories["dialog"]))
    require(summary != dialog and account_tags[summary] != account_tags[dialog],
            "Summary and per-dialog notifications must have distinct account-derived tags")
    return (f"STATIC: all {counts['summary'] + counts['dialog']} summary/dialog notify+cancel sites "
            "use separate account-derived tags; " + str(counts["wallet"]) + " wallet sites preserve account IDs.")


def compact(source: str) -> str:
    return re.sub(r"\s+", "", mask_noncode(source, strings=False))


def verify_notification_intents(repo: Path) -> str:
    source = read(repo, NOTIFICATIONS)
    definition = extract_definition(source, r"private\s+void\s+setNotificationIntentIdentity\s*\(\s*Intent\s+intent\s*,\s*String\s+purpose\s*,\s*long\s+dialogId\s*\)")
    body = compact(definition[definition.index("{") + 1:definition.rindex("}")])
    require(body == ('NotificationAccountIdentity.attach(intent,currentAccount);'
                     'intent.setData(newUri.Builder().scheme("chelp-notification")'
                     '.authority(Integer.toString(currentAccount))'
                     '.appendPath(NotificationAccountIdentity.sessionKey(currentAccount)).appendPath(purpose)'
                     '.appendPath(Long.toString(dialogId)).build());'),
            "Notification Intent identity must include account, persistent login session, action purpose and dialog ID")

    # Expected distinct source call sites, not a substitute Android PendingIntent implementation.
    expectations = {
        ("NotificationRepeat", '"repeat"', "0"),
        ("NotificationDismissReceiver", '"summary-dismiss"', "0"),
        ("NotificationCallbackReceiver", '"summary-callback-"+lastMessageObject.getId()+"-"+a+"-"+b', "dialog_id"),
        ("PopupReplyReceiver", '"popup-reply"', "0"),
        ("WearReplyReceiver", '"reply-"+topicId', "dialogId"),
        ("AutoMessageHeardReceiver", '"read"', "dialogId"),
        ("NotificationDismissReceiver", 'dialogKey.story?"story-dismiss":"dialog-dismiss"', "dialogId"),
        ("CopyCodeReceiver", '"copy"', "dialogId"),
        ("NotificationCallbackReceiver", '"dialog-callback-"+rowsMid+"-"+r+"-"+c', "dialogId"),
    }
    identity_calls = [
        (match, arguments) for match, arguments in calls(source, r"\bsetNotificationIntentIdentity")
        if arguments and re.fullmatch(r"\w+", arguments[0])
    ]
    require(len(identity_calls) == len(expectations),
            f"Expected {len(expectations)} action identity assignments; got {len(identity_calls)}")
    covered: set[tuple[str, str, str]] = set()
    used_assignments: set[int] = set()
    total = 0
    masked = mask_noncode(source)
    for match, arguments in calls(source, r"PendingIntent\.(getBroadcast|getService)"):
        total += 1
        require(len(arguments) == 4, "Unexpected PendingIntent broadcast/service overload")
        variable = arguments[2]
        require(re.fullmatch(r"\w+", variable) is not None, f"Unrecognized Intent argument: {variable}")
        declarations = list(re.finditer(
            r"\bIntent\s+" + re.escape(variable)
            + r"\s*=\s*new\s+Intent\s*\(\s*ApplicationLoader\.applicationContext\s*,\s*(\w+)\.class\s*\)",
            masked[:match.start()]))
        require(declarations, f"No explicit Intent declaration for {variable}")
        declaration = declarations[-1]
        assignments = [(identity_match, identity_arguments)
                       for identity_match, identity_arguments in identity_calls
                       if declaration.end() < identity_match.start() < match.start()
                       and identity_arguments[0] == variable]
        require(len(assignments) == 1,
                f"{declaration.group(1)}: expected one account identity assignment before PendingIntent creation")
        assignment, identity_arguments = assignments[0]
        require(len(identity_arguments) == 3, "Unexpected identity helper argument count")
        purpose, dialog = map(compact, identity_arguments[1:])
        key = (declaration.group(1), purpose, dialog)
        require(key in expectations, f"Unexpected or incomplete action identity: {key}")
        # A later direct setData would overwrite the validated account identity.
        intervening = masked[assignment.end():match.start()]
        require(re.search(r"\b" + re.escape(variable) + r"\.setData\s*\(", intervening) is None,
                f"Account identity is overwritten before using {variable}")
        covered.add(key)
        used_assignments.add(assignment.start())
    require(covered == expectations, f"Missing protected notification actions: {expectations - covered}")
    require(len(used_assignments) == len(identity_calls), "An identity assignment is unused")
    require(total == 10, f"Expected 10 PendingIntent broadcast/service sites (including both popup API branches); got {total}")
    return ("STATIC: account/login-session/purpose/dialog data URI helper covers all 10 broadcast/service PendingIntent sites "
            "through 9 assignments; callback message/button and reply topic identifiers are preserved. "
            "This checks source wiring, not Android Intent matching at runtime.")


def verify_notification_shortcuts(repo: Path) -> str:
    source = read(repo, NOTIFICATIONS)
    create = extract_definition(source, r"private\s+String\s+createNotificationShortcut\s*\([^)]*\)")
    canonical = compact(create)
    require('Stringid="ndid_"+currentAccount+"_"+did;' in canonical,
            "Notification shortcut IDs must contain currentAccount and the dialog ID")
    require('NotificationAccountIdentity.attach(shortcutIntent,currentAccount);' in canonical,
            "Notification shortcut navigation must retain its account and login session")
    media = read(repo, "TMessagesProj/src/main/java/org/telegram/messenger/MediaDataController.java")
    uninstall = extract_definition(media, r"public\s+void\s+uninstallShortcut\s*\(\s*long\s+dialogId\s*,\s*int\s+type\s*\)")
    require('arrayList.add("ndid_"+currentAccount+"_"+dialogId);' in compact(uninstall),
            "Shortcut removal key must match the account-specific creation key")
    return "STATIC: notification shortcut create/remove keys include account+dialog; shortcut Intent attaches currentAccount and login identity."


def verify_resources(repo: Path) -> str:
    resources = repo / "TMessagesProj/src/main/res"
    paths = sorted(resources.glob("values*/chelp_strings.xml"))
    require(paths, "No Chelp string resources were found")
    keys_by_locale: dict[str, set[str]] = {}
    for path in paths:
        root = ET.fromstring(path.read_text(encoding="utf-8"))
        require(root.tag == "resources", f"Unexpected XML root in {path}")
        keys: set[str] = set()
        for node in root:
            require(node.tag == "string", f"Unexpected XML child {node.tag} in {path}")
            key = node.get("name")
            require(key is not None and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) is not None,
                    f"Invalid Android string-resource name in {path}")
            require(key not in keys, f"Duplicate {key} in {path}")
            require(bool("".join(node.itertext()).strip()), f"Empty translation for {key} in {path}")
            keys.add(key)
        keys_by_locale[path.parent.name] = keys
    require("values" in keys_by_locale, "Default Chelp translations are missing")
    baseline = keys_by_locale["values"]
    require(baseline, "Default Chelp translations are empty")
    for locale, keys in keys_by_locale.items():
        require(keys == baseline, f"Chelp resource keys differ for {locale}: {keys ^ baseline}")
    entry = read(repo, "TMessagesProj/src/main/java/org/telegram/ui/ChelpEntry.java")
    used = set(re.findall(r"\bR\.string\.(Chelp\w+)", mask_noncode(entry)))
    require(used and used <= baseline, f"ChelpEntry resource references are not defined: {used - baseline}")
    root_build = compact(read(repo, "build.gradle"))
    require('localeFilters+=["zh","zh-rCN","zh-rTW"]' in root_build,
            "Shared app resource configuration must retain Chelp Chinese locale resources")
    return (f"PARSED: {len(paths)} Chelp XML locale files, {len(baseline)} matching nonempty keys each; "
            "ChelpEntry references resolve; shared locale filters retain Chinese. "
            "Android aapt/resource compilation is not performed.")


def verify_diff(repo: Path) -> str:
    result = run(["git", "diff", "--check"], cwd=repo)
    require(result.returncode == 0, "git diff --check failed:\n" + result.stdout + result.stderr)
    return "git diff --check passed for tracked changes; new Chelp XML files were parsed separately."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repo", type=Path, help="Telegram Android source root after applying the Chelp patch")
    parser.add_argument("--compiler", default="g++", help="Local C++ compiler executable (default: g++)")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--native-only", action="store_true", help="Run only the compiled factory test (for environments with different executable permissions)")
    scope.add_argument("--static-only", action="store_true", help="Run only source/XML/Git checks; no native executable is compiled or run")
    arguments = parser.parse_args()
    repo = arguments.repo.resolve()
    require((repo / "TMessagesProj").is_dir(), f"Not a Telegram Android source root: {repo}")
    print(f"Repository: {repo}", flush=True)
    if not arguments.native_only:
        revision = run(["git", "rev-parse", "HEAD"], cwd=repo)
        if revision.returncode == 0:
            print("Git HEAD: " + revision.stdout.strip(), flush=True)
    checks = [
        ("Account capacities and add-account arithmetic", lambda: verify_capacity(repo)),
        ("Actual native singleton factory behavior", lambda: verify_native_factory(repo, arguments.compiler)),
        ("Notification tag separation", lambda: verify_notification_tags(repo)),
        ("Notification PendingIntent separation", lambda: verify_notification_intents(repo)),
        ("Notification shortcut separation", lambda: verify_notification_shortcuts(repo)),
        ("Chelp string resources", lambda: verify_resources(repo)),
        ("Patch whitespace", lambda: verify_diff(repo)),
    ]
    if arguments.native_only:
        checks = [checks[1]]
        print("Scope: native factory only; source/XML/Git checks are excluded.", flush=True)
    elif arguments.static_only:
        checks = checks[:1] + checks[2:]
        print("Scope: source/XML/Git only; native execution is excluded.", flush=True)
    failures = 0
    for title, check in checks:
        try:
            detail = check()
        except (VerificationError, OSError, ET.ParseError, SyntaxError) as error:
            failures += 1
            print(f"FAIL {title}: {error}", flush=True)
        else:
            print(f"PASS {title}: {detail}", flush=True)
    print(f"\nResult: {len(checks) - failures}/{len(checks)} checks passed.", flush=True)
    print("Limits: no complete Gradle/Android/JNI build, no APK, no device UI, no real account login, "
          "no push-delivery or Telegram-network test. Structural notification checks do not execute Android PendingIntent behavior.", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (VerificationError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(2)
