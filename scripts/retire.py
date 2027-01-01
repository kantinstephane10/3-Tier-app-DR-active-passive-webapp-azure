"""Review and apply the same set of workload deletions. Never manage bootstrap here."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path


def review(plan, subscription, prefix, scope, sha, state):
    groups = {f"rg-{prefix}-{region}".lower() for region in ("global", "primary", "secondary")}
    rows = []
    for r in plan.get("resource_changes", []):
        change = r["change"]
        if r.get("mode") == "data" or change["actions"] == ["no-op"]:
            continue
        if change["actions"] != ["delete"]:
            raise ValueError("Only deletion plans are accepted")
        rid = change["before"]["id"]
        parts = rid.lower().split("/")
        if (len(parts) < 9 or parts[:4] != ["", "subscriptions", subscription.lower(), "resourcegroups"]
                or parts[4] not in groups or parts[5] != "providers"):
            raise ValueError("Unexpected target outside workload groups: " + r["address"])
        if scope == "KEEP_VAULT" and ("microsoft.recoveryservices" in parts or r["address"].startswith("module.backup")):
            raise ValueError("Backup resources in protected plan")
        rows.append((r["address"], rid))
    if not rows:
        raise ValueError("No workload deletions planned")
    payload = [scope, subscription, prefix, sha, state, sorted(rows)]
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest(), sorted(rows)


def main():
    e = os.environ
    op, scope = e["OPERATION"], e["SCOPE"]
    if op not in ("PREVIEW", "DESTROY") or scope not in ("KEEP_VAULT", "ALL_WORKLOAD"):
        raise ValueError("Invalid retirement mode")
    opts = json.loads(e.get("LAB_OPTIONS") or "{}")
    prefix = opts.get("prefix", "kt-lab")
    sub = e["ARM_SUBSCRIPTION_ID"]
    if not re.fullmatch("[a-z0-9-]+", prefix) or not sub or not re.fullmatch("[a-z0-9]{3,24}", e["STATE_ACCOUNT"]):
        raise ValueError("Check subscription, prefix and state account")
    e.update(TF_VAR_subscription_id=sub, TF_VAR_tenant_id=e["ARM_TENANT_ID"])
    tf = ["terraform", "-chdir=environments/lab"]
    subprocess.run(tf + ["init", "-input=false", "-lockfile=readonly",
        "-backend-config=storage_account_name=" + e["STATE_ACCOUNT"],
        "-backend-config=container_name=tfstate", "-backend-config=key=infrastructure.tfstate"], check=True)
    with tempfile.TemporaryDirectory() as tmp:
        options = Path(tmp) / "options.tfvars.json"
        options.write_text(json.dumps(opts))
        saved = tmp + "/destroy.tfplan"
        args = ["plan", "-destroy", "-input=false", "-lock-timeout=5m", "-var-file=" + str(options),
                "-var=stage=" + e["ROLLOUT"], "-out=" + saved]
        if scope == "KEEP_VAULT":
            targets = ["module.network", "module.bastion", "module.regional", "module.edge", "module.dns",
                       "azurerm_virtual_network_peering.primary_to_secondary", "azurerm_virtual_network_peering.secondary_to_primary",
                       "azurerm_subnet.pg", "azurerm_private_dns_zone.pg", "azurerm_private_dns_zone_virtual_network_link.pg",
                       "azurerm_postgresql_flexible_server.writer", "azurerm_postgresql_flexible_server.standby",
                       "azurerm_postgresql_flexible_server_database.permits"]
            args.extend("-target=" + t for t in targets)
        subprocess.run(tf + args, check=True)
        plan = json.loads(subprocess.check_output(tf + ["show", "-json", saved]))
        digest, rows = review(plan, sub, prefix, scope, e["GITHUB_SHA"], e["STATE_ACCOUNT"])
        with open(e["GITHUB_STEP_SUMMARY"], "a") as out:
            print("## Proposed deletions\n\nReview token `" + digest + "`\n\n~~~", file=out)
            for address, rid in rows:
                print(address, rid, file=out)
            print("~~~", file=out)
        if op == "DESTROY":
            if scope == "ALL_WORKLOAD":
                for address, rid in rows:
                    if "/microsoft.recoveryservices/vaults/" in rid.lower() and "/backuppolicies/" not in rid.lower():
                        items = subprocess.check_output(["az", "backup", "item", "list", "-g", rid.split("/")[4],
                            "--vault-name", rid.split("/")[-1], "-o", "json"], text=True)
                        if json.loads(items):
                            raise ValueError("Vault still contains items. Use KEEP_VAULT or review retention separately.")
            if e.get("TOKEN") != digest or e.get("CONFIRM") != f"DESTROY {prefix} {scope} DATA-EXPORTED":
                raise ValueError("Review the current preview and acknowledge database loss")
            subprocess.run(tf + ["apply", "-input=false", "-lock-timeout=5m", saved], check=True)
            subprocess.run(tf + ["state", "list"], check=True)


if __name__ == "__main__":
    main()
