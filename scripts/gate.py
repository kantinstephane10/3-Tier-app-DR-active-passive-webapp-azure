"""Fail closed if a required phase is absent or a critical finding exists."""
import json
import sys
from pathlib import Path


def check(summary, phase):
    if summary.get("scan_complete") is not True or phase not in summary.get("phases", []):
        raise SystemExit("Incomplete security scan")
    if summary.get("critical_count") != 0:
        raise SystemExit("Critical findings must be resolved. Review the redacted report.")


if __name__ == "__main__":
    check(json.loads(Path("reports/security/summary.json").read_text()), sys.argv[1])
