#!/usr/bin/env python3
"""Run forwarding host regressions with Python and a local JDK."""

import argparse
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    directory = Path(__file__).resolve().parent
    jdk = args.jdk.resolve(strict=True)
    tests = (
        ("verify_forwarding_entry_wiring.py", ()),
        ("forwarding_options_test.py", ("--jdk", str(jdk))),
        ("forward_receipt_test.py", ("--jdk", str(jdk))),
        ("forward_group_store_test.py", ("--jdk", str(jdk))),
        ("forward_group_selection_test.py", ("--jdk", str(jdk))),
        ("forward_error_cleanup_test.py", ("--jdk", str(jdk))),
    )
    for name, options in tests:
        subprocess.run([sys.executable, "-B", str(directory / name), *options], check=True)
    print("PASS: forwarding host regressions. Device delivery and restart recovery require separate evidence.")


if __name__ == "__main__":
    main()
