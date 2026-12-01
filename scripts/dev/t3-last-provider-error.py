#!/usr/bin/env python3
"""Print the real error behind T3's "The provider could not start this turn".

T3 wraps every provider-start exception in a generic UI message. The underlying
cause is recorded in its trace log as an `AcpAdapterV2.startTurn` failure span.

Usage:
    scripts/dev/t3-last-provider-error.sh [--log-dir DIR] [--all]

Exit 0 when a provider-start failure was printed, 1 when none was found.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import datetime, timezone


def trace_files(log_dir: str) -> list[str]:
    files = glob.glob(os.path.join(log_dir, "server.trace.ndjson*"))
    return sorted(files, key=os.path.getmtime, reverse=True)


def failures(path: str):
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if "AcpAdapterV2.startTurn" not in line or '"Failure"' not in line:
                continue
            try:
                span = json.loads(line)
            except json.JSONDecodeError:
                continue
            if span.get("name") != "AcpAdapterV2.startTurn":
                continue
            cause = (span.get("exit") or {}).get("cause") or ""
            if cause:
                yield span, cause


def human_time(span: dict) -> str:
    raw = span.get("startTimeUnixNano")
    try:
        seconds = int(raw) / 1_000_000_000
        return datetime.fromtimestamp(seconds, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return "unknown-time"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--log-dir", default=os.path.expanduser("~/.t3/userdata/logs"))
    parser.add_argument("--all", action="store_true", help="print every recorded failure")
    args = parser.parse_args()

    found = 0
    for path in trace_files(args.log_dir):
        for span, cause in failures(path):
            found += 1
            print(f"when: {human_time(span)}")
            print(f"log:  {path}")
            print("cause:")
            for line in cause.splitlines():
                print(f"  {line}")
            print()
            if not args.all:
                return 0
    if not found:
        print(f"no provider-start failure found under {args.log_dir}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
