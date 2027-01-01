"""Roll a tested SHA-256 package across one regional Flexible VMSS."""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen


def cli(*args):
    return subprocess.check_output(
        ["az", *args, "--only-show-errors", "--output", "json"], text=True
    )


def promote(region, digest):
    if not re.fullmatch("[a-f0-9]{64}", digest) or region not in {
        "primary",
        "secondary",
    }:
        raise ValueError("Invalid deployment target")
    prefix = os.getenv("PREFIX") or "kt-lab"
    group = f"rg-{prefix}-{region}"
    name = f"vmss-{prefix}-{region}-app"
    base = [
        "--account-name",
        os.environ["STORAGE"],
        "--container-name",
        "releases",
        "--auth-mode",
        "login",
    ]
    pointer = region + ".txt"

    def exists(blob):
        return json.loads(cli("storage", "blob", "exists", *base, "--name", blob))[
            "exists"
        ]

    def hosts():
        vms = json.loads(cli("vm", "list", "-g", group))
        ids = sorted(
            v["id"]
            for v in vms
            if ((v.get("virtualMachineScaleSet") or {}).get("id", ""))
            .split("/")[-1]
            .lower()
            == name.lower()
        )
        if len(ids) < 2:
            raise RuntimeError("Require at least two application instances per region")
        return ids

    def activate(vm, sha):
        command = f"set -e; cloud-init status --wait >/dev/null; python3 /usr/local/bin/govpermit-install.py {sha}"
        result = json.loads(
            cli(
                "vm",
                "run-command",
                "invoke",
                "--ids",
                vm,
                "--command-id",
                "RunShellScript",
                "--scripts",
                command,
            )
        )
        if not any("HEALTHY " + sha in m["message"] for m in result["value"]):
            raise RuntimeError("VM failed activation or readiness check")
        print("Ready:", vm.split("/")[-1], sha, flush=True)

    def publish(sha):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / pointer
            f.write_text(sha)
            cli(
                "storage",
                "blob",
                "upload",
                *base,
                "--file",
                str(f),
                "--name",
                pointer,
                "--overwrite",
                "true",
            )

    if not exists(digest + ".tgz"):
        raise RuntimeError("Missing release")
    previous = None
    if exists(pointer):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / pointer
            cli(
                "storage",
                "blob",
                "download",
                *base,
                "--name",
                pointer,
                "--file",
                str(f),
            )
            previous = f.read_text().strip()
            if not re.fullmatch("[a-f0-9]{64}", previous) or not exists(
                previous + ".tgz"
            ):
                raise RuntimeError("Rollback package unavailable")
    targets = hosts()
    try:
        for vm in targets:
            activate(vm, digest)
        publish(digest)
        for vm in set(hosts()) - set(targets):
            activate(vm, digest)
        if region == "primary":
            url = os.environ["PUBLIC_URL"].rstrip("/")
            if not re.fullmatch("https://[a-zA-Z0-9.-]+", url):
                raise ValueError("Invalid public URL")
            for retry in range(12):
                try:
                    with urlopen(url + "/api/health", timeout=10) as r:
                        result = json.load(r)
                    if result.get("release") == digest and result.get("status") == "ok":
                        return
                except (OSError, ValueError):
                    pass
                time.sleep(10)
            raise RuntimeError("Front Door did not return the expected release")
    except Exception:
        if previous and previous != digest:
            publish(previous)
            for vm in hosts():
                try:
                    activate(vm, previous)
                except Exception:
                    print(
                        "Manual recovery required:", vm.split("/")[-1], file=sys.stderr
                    )
        else:
            print(
                "No different previous release. Check every VM and pointer before retry.",
                file=sys.stderr,
            )
        raise


if __name__ == "__main__":
    promote(*sys.argv[1:])
