"""VM-side activation. Only the VM identity reads the runtime secret."""

import fcntl
import hashlib
import json
import os
import re
import sys
import shutil
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path("/opt/govpermit")
ENV = Path("/etc/govpermit.env")


def token(resource):
    query = urlencode({"api-version": "2018-02-01", "resource": resource})
    req = Request(
        "http://169.254.169.254/metadata/identity/oauth2/token?" + query,
        headers={"Metadata": "true"},
    )
    with urlopen(req, timeout=10) as reply:
        return json.load(reply)["access_token"]


def fetch(url, resource):
    req = Request(
        url,
        headers={
            "Authorization": "Bearer " + token(resource),
            "x-ms-version": "2023-11-03",
        },
    )
    with urlopen(req, timeout=90) as reply:
        return reply.read()


def run(*args):
    subprocess.run(args, check=True, timeout=240)


def switch(folder):
    link = ROOT / "next"
    link.unlink(missing_ok=True)
    link.symlink_to(folder)
    link.replace(ROOT / "current")


def health(digest):
    for _ in range(30):
        try:
            with urlopen("http://127.0.0.1:8080/api/health", timeout=2) as reply:
                if json.load(reply)["release"] == digest:
                    return
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(2)
    raise RuntimeError("Readiness failed")


def activate():
    account, vault, region = Path("/etc/govpermit-target").read_text().split()
    request = Request(
        "http://169.254.169.254/metadata/instance/compute/location?api-version=2021-02-01&format=text",
        headers={"Metadata": "true"},
    )
    with urlopen(request, timeout=5) as reply:
        if region != "primary" or reply.read().strip().lower() != b"eastus2":
            raise RuntimeError("Restored hosts must use their backed-up release")
    base = f"https://{account}.blob.core.windows.net/releases/"
    try:
        digest = (
            sys.argv[1]
            if len(sys.argv) == 2
            else fetch(base + region + ".txt", "https://storage.azure.com/")
            .decode()
            .strip()
        )
    except HTTPError as exc:
        if exc.code == 404 and not (ROOT / "current").exists():
            print("Awaiting first release")
            return
        raise
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Invalid release pointer")
    previous = (ROOT / "current").resolve() if (ROOT / "current").exists() else None
    if previous and previous.name == digest:
        health(digest)
        print("HEALTHY", digest)
        return
    release = ROOT / digest
    data = fetch(base + digest + ".tgz", "https://storage.azure.com/")
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Checksum mismatch")
    if release.exists():
        shutil.rmtree(release)
    release.mkdir(mode=0o755)
    with tempfile.TemporaryFile() as stream:
        stream.write(data)
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as bundle:
            bundle.extractall(release, filter="data")
    run("python3", "-m", "venv", str(release / "venv"))
    python = str(release / "venv/bin/python")
    run(
        python,
        "-m",
        "pip",
        "install",
        "--no-index",
        "--find-links",
        str(release / "wheels"),
        "-r",
        str(release / "requirements.lock"),
    )
    secret = fetch(
        f"https://{vault}.vault.azure.net/secrets/govpermit-runtime?api-version=7.4",
        "https://vault.azure.net",
    )
    values = json.loads(json.loads(secret)["value"])
    required = {"GOV_DSN", "GOV_CLIENT", "GOV_CLIENT_SECRET", "GOV_TENANT", "GOV_URL"}
    if set(values) != required or any(
        not v or any(c in v for c in "\n\r'") for v in values.values()
    ):
        raise ValueError("Invalid Key Vault configuration")
    values.update(
        GOV_MODE="azure",
        GOV_CA="/etc/ssl/certs/ca-certificates.crt",
        GOV_RELEASE=digest,
    )
    old_env = ENV.read_bytes() if ENV.exists() else None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir="/etc", delete=False) as temp:
            for key, value in values.items():
                temp.write(f"{key}='{value}'\n")
        os.replace(temp.name, ENV)
        switch(release)
        run("systemctl", "disable", "--now", "azure-demo.service")
        run("systemctl", "enable", "govpermit.service")
        run("systemctl", "restart", "govpermit.service")
        health(digest)
    except Exception:
        if previous and old_env:
            switch(previous)
            ENV.write_bytes(old_env)
            run("systemctl", "restart", "govpermit.service")
        else:
            run("systemctl", "disable", "--now", "govpermit.service")
            (ROOT / "current").unlink(missing_ok=True)
            run("systemctl", "enable", "--now", "azure-demo.service")
        raise
    print("HEALTHY", digest)


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True)
    with open("/run/govpermit-release.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        activate()
