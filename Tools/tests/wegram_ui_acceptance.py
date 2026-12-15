#!/usr/bin/env python3
"""Private A/B acceptance. Host checks and device evidence have separate verdicts."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[1]
sys.path[:0] = [str(TESTS), str(TESTS.parent / "release")]
from apk_release import inspect_apk
from release_common import ABI, PACKAGE, SIGNER
from android_emulator_smoke import Failed, Unavailable
import run_wegram_regressions as regressions


def catalog():
    definition = json.loads((TESTS / "acceptance_cases.json").read_text(encoding="utf-8"))
    rows = definition["cases"]
    if definition["schema_version"] != 1 or [row["id"] for row in rows] != [f"WG-{i:02}" for i in range(1, 7)]:
        raise ValueError("Expected exactly six versioned UI scenarios")
    for row in rows:
        if (row["status"] != "NOT_RUN" or row["clients"] != (["A", "B"] if row["id"] == "WG-05" else ["A"])
                or not all(row[k] for k in ("title", "prerequisites", "steps", "assertions", "evidence", "host_tests"))):
            raise ValueError("Invalid UI scenario")
    return rows


def host_plan(rows):
    registered = {c.file: c for suite in regressions.SUITES.values() for c in suite.checks}
    return [registered[name] for name in dict.fromkeys(f for row in rows for f in row["host_tests"])]


def new_report(rows):
    return {"generatedUtc": datetime.now(timezone.utc).isoformat(), "devices": {}, "hostChecks": [],
            "compatibility16KB": "NOT_VERIFIED", "cases": [
                {"id": r["id"], "title": r["title"], "clients": r["clients"], "status": "NOT_RUN",
                 "hostTests": r["host_tests"], "reason": "尚未执行实机操作。", "evidence": []}
                for r in rows]}


def candidate(args):
    manifest = json.loads(args.manifest.read_text("utf-8-sig"))
    facts = inspect_apk(args.apk, args.sdk / "build-tools/36.0.0", regressions.executable(args.jdk, "java"),
                        expected_abis=(ABI,))
    if (facts["buildType"] != "release" or facts["diagnosticEnabled"] or facts["packageName"] != PACKAGE
            or facts["signingCertificateSha256"] != SIGNER or facts["versionCode"] < 74409
            or any(facts[k] != manifest[k] for k in ("apkSha256", "versionCode", "versionName",
                                                    "packageName", "signingCertificateSha256"))):
        raise Failed("Candidate does not match the signed acceptance build")
    return facts


def connect(args, report, facts):
    from wegram_qa_clients import Client
    if not args.clients:
        raise Unavailable("No authorized A/B mapping")
    mapping = json.loads(args.clients.read_text("utf-8-sig"))
    if (not isinstance(mapping, dict) or set(mapping) != {"A", "B"} or
            not all(isinstance(v, str) and v.strip() for v in mapping.values()) or mapping["A"] == mapping["B"]):
        raise Unavailable("Select two distinct clients")
    adb = args.sdk / "platform-tools" / ("adb.exe" if sys.platform == "win32" else "adb")
    clients = {alias: Client(adb, args.port, mapping[alias]) for alias in ("A", "B")}
    for alias, device in clients.items():
        report["devices"][alias] = device.probe()
    if not clients["A"].identity or not clients["B"].identity or not clients["A"].identity.isdisjoint(clients["B"].identity):
        raise Unavailable("Cannot prove the clients are on two independent Android systems")
    for alias, device in clients.items():
        report["devices"][alias]["application"] = device.prepare(
            args.apk, facts, args.sdk / "build-tools/36.0.0", regressions.executable(args.jdk, "java"),
            install=args.phase == "prepare", known_apks=getattr(args, "prior_apk", ()))
    return clients


def block(report, reason):
    for r in report["cases"]:
        if r["status"] == "NOT_RUN":
            r.update(status="BLOCKED", reason=reason)


def execute(args, rows, report):
    if args.phase == "host":
        for check in host_plan(rows):
            result = regressions.execute(check, args.jdk, {})
            report["hostChecks"].append(result)
            print(result["status"], check.file)
        return 0 if all(c["status"] == "PASS" for c in report["hostChecks"]) else 1
    facts = candidate(args)
    report["candidate"] = {k: facts[k] for k in ("apkFileName", "apkSha256", "versionName", "versionCode",
                                                "signingCertificateSha256", "packageName", "abis", "zipalign16KiB")}
    if not args.clients:
        block(report, "没有两台已明确指定的测试手机，尚未登录，也没有取得实际控件定位和截图。")
        return 2
    clients = connect(args, report, facts)
    if args.phase == "prepare":
        report["preparation"] = "LAUNCHED"
        block(report, "已向两个客户端发送启动命令，待用户核对登录页并完成专用账号登录。")
        return 0
    from wegram_qa_capture import capture, record_long_press, CaptureBlocked
    row, = report["cases"]
    try:
        if args.phase == "hold":
            selector = json.loads(args.selector.read_text("utf-8-sig"))
            evidence = record_long_press(clients["A"], PACKAGE, args.output, "WG-02-A", selector["by"], selector["value"])
        else:
            evidence = capture(clients[args.client], PACKAGE, args.output, f"{row['id']}-{args.client}")
    except CaptureBlocked:
        block(report, "未确认目标界面、唯一节点或有效录制条件，未取得可判定的证据。")
        return 2
    row["evidence"].append(evidence)
    row["reason"] = "已采集当前页面，完整交互序列和断言尚未验证。"
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("host", "report", "prepare", "observe", "hold"))
    p.add_argument("--output", type=Path, required=True, help="New private directory outside the repository")
    p.add_argument("--jdk", type=Path, required=True)
    p.add_argument("--sdk", type=Path)
    p.add_argument("--apk", type=Path)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--prior-apk", action="append", type=Path, default=[],
                   help="Allowlisted previous signed APK. Repeat for multiple exact upgrade baselines.")
    p.add_argument("--clients", type=Path, help="Private JSON mapping A and B to explicitly authorized serials")
    p.add_argument("--port", choices=(5037, 15037), type=int, default=5037)
    p.add_argument("--case", action="append", choices=[row["id"] for row in catalog()])
    p.add_argument("--client", choices=("A", "B"), default="A")
    p.add_argument("--logged-in", action="store_true")
    p.add_argument("--selector", type=Path, help="Confirmed unique contact tab selector from the private hierarchy")
    a = p.parse_args()
    rows = [row for row in catalog() if not a.case or row["id"] in a.case]
    if any(f and f.resolve().is_relative_to(REPO) for f in (a.output, a.clients, a.selector)):
        p.error("Keep private test inputs and evidence outside the repository.")
    if a.phase != "host" and not all((a.sdk, a.apk, a.manifest)):
        p.error("A candidate, release manifest and SDK are required.")
    if a.phase in ("observe", "hold"):
        if not a.logged_in or len(rows) != 1 or a.client not in rows[0]["clients"]:
            p.error("Confirm login on both devices, select one case and a matching client.")
        if a.phase == "hold" and (a.case != ["WG-02"] or not a.selector):
            p.error("Long press requires WG-02 and the verified selector.")
    elif a.logged_in or a.selector:
        p.error("No UI collection in this phase.")
    if a.phase == "report" and a.clients:
        p.error("Report without devices is offline. Use prepare for the explicitly selected pair.")
    a.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = new_report(rows)
    report["phase"] = a.phase
    try:
        result = execute(a, rows, report)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError, Failed, Unavailable) as exc:
        # Never persist raw ADB commands, serials, selectors, contents of the UI or login errors.
        report["errorType"] = type(exc).__name__
        block(report, "设备未就绪或候选包、签名、版本、独立客户端校验未通过。未执行场景。")
        result = 2
    (a.output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    print("UI scenarios:", ", ".join(row["id"]+"="+row["status"] for row in report["cases"]))
    return result


if __name__ == "__main__":
    sys.exit(main())
