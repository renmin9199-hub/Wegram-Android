#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the packaged APK manifest for wegram's ordinary-install requirements.

Uses only Python's standard library and the supplied Android SDK aapt2 binary.
This does not install the APK or establish device compatibility or UI behavior.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path


EXPECTED_PACKAGE = "app.wegram.android.beta"
SMS_RETRIEVER_PERMISSION = "com.google.android.gms.auth.api.phone.permission.SEND"


def manifest_attributes(tree: str) -> tuple[dict[str, str], dict[str, str], list[dict[str, str]], list[dict[str, str]]]:
    stack: list[tuple[int, str]] = []
    manifest: dict[str, str] = {}
    application: dict[str, str] = {}
    receivers: list[dict[str, str]] = []
    permissions: list[dict[str, str]] = []
    manifest_count = application_count = 0
    for line in tree.splitlines():
        element = re.match(r"^(\s*)E:\s+([^\s(]+)", line)
        if element:
            indent, name = len(element.group(1)), element.group(2)
            while stack and stack[-1][0] >= indent:
                stack.pop()
            stack.append((indent, name))
            path = tuple(node[1] for node in stack)
            manifest_count += path == ("manifest",)
            application_count += path == ("manifest", "application")
            if path == ("manifest", "application", "receiver"):
                receivers.append({})
            elif path in (("manifest", "uses-permission"), ("manifest", "uses-permission-sdk-23")):
                permissions.append({})
            continue
        attribute = re.match(r"^\s*A:\s+([^=\s]+)=(.*)$", line)
        if not attribute:
            continue
        name = re.sub(r"\([^)]*\)$", "", attribute.group(1)).rsplit(":", 1)[-1]
        path = tuple(node[1] for node in stack)
        target = None
        if path == ("manifest",):
            target = manifest
        elif path == ("manifest", "application"):
            target = application
        elif path == ("manifest", "application", "receiver"):
            target = receivers[-1]
        elif path in (("manifest", "uses-permission"), ("manifest", "uses-permission-sdk-23")):
            target = permissions[-1]
        if target is not None:
            target[name] = attribute.group(2).strip()
    if manifest_count != 1 or application_count != 1:
        raise ValueError("Expected exactly one root manifest and one direct application element")
    return manifest, application, receivers, permissions


def string_value(raw: str | None) -> str:
    if raw is None:
        return ""
    if not raw.startswith('"'):
        raise ValueError("Expected a literal string in the packaged manifest")
    value, _ = json.JSONDecoder().raw_decode(raw)
    return value


def test_only_is_false(raw: str | None) -> bool:
    if raw is None:
        return True  # Android's default is false.
    value = raw.strip().lower()
    if value in ("true", "false"):
        return value == "false"
    # Accept the numeric spelling used by some Android SDK dump versions.
    value = re.sub(r"^\(type\s+0x12\)", "", value).strip()
    try:
        return int(value, 0) == 0
    except ValueError:
        raise ValueError("Cannot establish the packaged android:testOnly value") from None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apk", required=True, type=Path)
    parser.add_argument("--aapt2", required=True, type=Path)
    args = parser.parse_args()
    if not args.apk.is_file() or not args.aapt2.is_file():
        print("ERROR: --apk and --aapt2 must point to existing files", file=sys.stderr)
        return 2
    try:
        result = subprocess.run(
            [str(args.aapt2.resolve()), "dump", "xmltree", "--file", "AndroidManifest.xml", str(args.apk.resolve())],
            text=True, encoding="utf-8", errors="replace", capture_output=True,
            timeout=30, check=False,
        )
        if result.returncode:
            print(f"ERROR: aapt2 could not read the packaged manifest (exit {result.returncode})", file=sys.stderr)
            return 2
        manifest, application, receivers, permissions = manifest_attributes(result.stdout)
        package = string_value(manifest.get("package"))
        version_name = string_value(manifest.get("versionName"))
        raw_version_code = manifest.get("versionCode", "")
        version_code = int(raw_version_code, 0) if raw_version_code else 0
        failures = []
        if not test_only_is_false(application.get("testOnly")):
            failures.append("android:testOnly=true blocks ordinary APK installation")
        if "split" in manifest:
            failures.append("Root manifest declares a split APK; a standalone APK is required")
        if package != EXPECTED_PACKAGE:
            failures.append(f"Application ID must be {EXPECTED_PACKAGE}; found {package!r}")
        if version_code <= 0:
            failures.append("A positive android:versionCode is required")
        if not version_name.strip():
            failures.append("A nonempty android:versionName is required")
        sms_receiver = [receiver for receiver in receivers
                        if string_value(receiver.get("name")) == "org.telegram.messenger.SmsReceiver"]
        if len(sms_receiver) != 1 or string_value(sms_receiver[0].get("permission")) != SMS_RETRIEVER_PERMISSION:
            failures.append("The merged SmsReceiver must require the Play services sender permission")
        if any(string_value(permission.get("name")) == SMS_RETRIEVER_PERMISSION for permission in permissions):
            failures.append("The app must not request the Play services sender permission")
        for message in failures:
            print("FAIL: " + message)
        if failures:
            return 1
        print(f"PASS: {args.apk.name}: {package}, versionCode={version_code}, versionName={version_name}")
        print("PASS: packaged manifest is standalone and android:testOnly is absent or false")
        print("PASS: SmsReceiver enforces the SMS Retriever sender permission without requesting it for the app")
        print("Scope: manifest checks only; no installation, device, login, or notification test was performed")
        return 0
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
