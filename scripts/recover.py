"""Incident operations only. Restore existing Linux OS disks. No release download."""
import ipaddress
import json
import os
import re
import subprocess
import uuid

SLOTS = ("app1", "app2", "web1", "web2")


def az(*args):
    raw = subprocess.check_output(["az", *args, "--only-show-errors", "-o", "json"], text=True)
    return json.loads(raw) if raw.strip() else {}


def valid(value, pattern):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError("Invalid incident input")
    return value


def execute(host, group, script):
    result = az("vm", "run-command", "invoke", "-g", group, "-n", host,
                "--command-id", "RunShellScript", "--scripts", "set -eu\n" + script + "\necho RECOVERY_OK")
    if not any("RECOVERY_OK" in v.get("message", "").splitlines() for v in result["value"]):
        raise RuntimeError("Check private VM logs for " + host)


def main():
    env = os.environ
    prefix = valid(env.get("PREFIX") or "kt-lab", "[a-z0-9][a-z0-9-]{0,32}")
    operation = env["OPERATION"]
    primary, secondary = f"rg-{prefix}-primary", f"rg-{prefix}-secondary"
    vault = ["-g", primary, "--vault-name", f"rsv-{prefix}-primary"]
    manifest = json.loads(env["MANIFEST"])
    if operation == "INVENTORY":
        for item in az("backup", "item", "list", *vault, "--backup-management-type", "AzureIaasVM", "--use-secondary-region"):
            vm = item["properties"]["friendlyName"]
            points = az("backup", "recoverypoint", "list", *vault, "--container-name", vm, "--item-name", vm,
                        "--backup-management-type", "AzureIaasVM", "--use-secondary-region")
            for point in points:
                print(vm, point["name"], point["properties"].get("recoveryPointTime"))
        return
    if operation not in ("RESTORE_DISKS", "REBUILD") or env["CONFIRM"] != f"{operation} {prefix} PRIMARY-FENCED":
        raise ValueError("Incident confirmation required")
    if not isinstance(manifest, dict) or not manifest or not set(manifest).issubset(SLOTS):
        raise ValueError("Specify app1, app2, web1 or web2")
    suffix = valid(env["SUFFIX"], "[a-z0-9]{3,12}")
    profile = ["-g", f"rg-{prefix}-global", "--profile-name", f"afd-{prefix}-{suffix}"]
    origin = az("afd", "origin", "show", *profile, "--origin-group-name", "regional", "--origin-name", "secondary")
    if origin["enabledState"] != "Disabled":
        raise ValueError("Isolate secondary before restore")
    if operation == "RESTORE_DISKS":
        storage = az("storage", "account", "show", "-g", secondary, "-n", valid(env["STAGING"], "[a-z0-9]{3,24}"))
        if storage["location"] != "centralus" or storage.get("allowBlobPublicAccess") is not False:
            raise ValueError("Require private staging container access in Central US")
        sources = set()
        for entry in manifest.values():
            vm = valid(entry["vm"], "[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}")
            valid(entry["point"], "[0-9]{1,40}")
            if vm.lower() in sources:
                raise ValueError("Duplicate source")
            sources.add(vm.lower())
            points = az("backup", "recoverypoint", "list", *vault, "--container-name", vm, "--item-name", vm,
                        "--backup-management-type", "AzureIaasVM", "--use-secondary-region")
            if not any(str(p["name"]) == entry["point"] for p in points):
                raise ValueError("Secondary recovery point unavailable for " + vm)
        for slot, entry in manifest.items():
            job = az("backup", "restore", "restore-disks", *vault, "--container-name", entry["vm"],
                     "--item-name", entry["vm"], "--rp-name", entry["point"], "--storage-account", storage["id"],
                     "--target-resource-group", secondary, "--use-secondary-region")
            print(slot, "submitted", job.get("name", "check secondary Backup Jobs"), flush=True)
        return

    digest = valid(env["EXPECTED_RELEASE"], "[0-9a-f]{64}")
    pg = az("postgres", "flexible-server", "show", "-g", secondary, "-n", f"gp-{suffix}-standby")
    if pg.get("replicationRole", (pg.get("replica") or {}).get("role")) not in ("None", "Primary") or pg["state"] != "Ready":
        raise ValueError("Promote PostgreSQL and verify writes first")
    fqdn = valid(pg["fullyQualifiedDomainName"], r"[a-z0-9-]+\.postgres\.database\.azure\.com")
    lb = az("network", "lb", "show", "-g", secondary, "-n", f"lb-{prefix}-secondary-app")
    ip = ipaddress.ip_address(lb["frontendIPConfigurations"][0]["privateIPAddress"])
    if ip not in ipaddress.ip_network("10.20.20.0/24"):
        raise ValueError("Unexpected internal load balancer")
    gateway = az("network", "application-gateway", "show", "-g", secondary, "-n", f"agw-{prefix}-secondary")
    fdid = str(uuid.UUID(az("afd", "profile", "show", *profile)["frontDoorId"]))
    disks = {}
    for slot, name in manifest.items():
        disk = az("disk", "show", "-g", secondary, "-n", valid(name, "[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}"))
        if disk["location"] != "centralus" or disk["osType"] != "Linux" or disk["diskState"] != "Unattached" or disk["id"] in disks.values():
            raise ValueError("Require distinct unattached restored Linux OS disks")
        disks[slot] = disk["id"]
    existing = {v["name"].lower() for kind in (["vm"], ["network", "nic"]) for v in az(*kind, "list", "-g", secondary)}
    for slot in manifest:
        host = f"dr-{prefix}-{slot}"
        if host in existing or host + "-nic" in existing:
            raise ValueError("Existing recovery VM or NIC. Inspect before resuming.")
    for slot in SLOTS:
        if slot not in disks:
            continue
        tier = slot[:-1]
        host = f"dr-{prefix}-{slot}"
        nic = host + "-nic"
        pool = (lb if tier == "app" else gateway)["id"] + "/backendAddressPools/" + tier
        az("network", "nic", "create", "-g", secondary, "-l", "centralus", "-n", nic,
           "--vnet-name", f"vnet-{prefix}-secondary", "--subnet", "snet-" + tier)
        az("vm", "create", "-g", secondary, "-l", "centralus", "-n", host, "--nics", nic,
           "--attach-os-disk", disks[slot], "--os-type", "linux", "--size", "Standard_D2s_v5",
           "--security-type", "Standard", "--tags", "recovery=backup", "tier=" + tier)
        if tier == "app":
            script = f"""systemctl disable --now azure-demo.service
test -d /opt/govpermit/current
grep -Fxq "GOV_RELEASE='{digest}'" /etc/govpermit.env
sed -i -E 's|^(GOV_DSN=.*@)[a-zA-Z0-9.-]+(:5432/)|\\1{fqdn}\\2|' /etc/govpermit.env
chmod 600 /etc/govpermit.env
grep -Fq '@{fqdn}:5432/' /etc/govpermit.env
systemctl restart govpermit.service
curl -fsS --retry 18 --retry-all-errors --retry-delay 5 http://localhost:8080/api/health | grep -Fq '{digest}'"""
        else:
            script = f"""sed -i -E 's|http://[0-9.]+:8080|http://{ip}:8080|g' /etc/nginx/sites-available/default
grep -Fq '{fdid}' /etc/nginx/snippets/frontdoor-guard.conf
nginx -t
systemctl restart nginx
curl -fsS --retry 18 --retry-all-errors --retry-delay 5 -H 'X-Azure-FDID: {fdid}' http://localhost/api/health | grep -Fq '{digest}'"""
        execute(host, secondary, script)
        config = az("network", "nic", "show", "-g", secondary, "-n", nic)["ipConfigurations"][0]["name"]
        az("network", "nic", "ip-config", "update", "-g", secondary,
           "--nic-name", nic, "-n", config,
           "--lb-address-pools" if tier == "app" else "--app-gateway-address-pools", pool)
        print(host, "healthy and registered. Public routing unchanged.", flush=True)


if __name__ == "__main__":
    main()
