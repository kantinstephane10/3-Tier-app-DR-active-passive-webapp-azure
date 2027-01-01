import os
import subprocess
import unittest
from pathlib import Path
from scripts.gate import check

ROOT = Path(__file__).resolve().parents[1]


class ActionsTests(unittest.TestCase):
    def preflight(self, op="PLAN", confirmation="", **options):
        env = dict(GITHUB_REF="refs/heads/main", ROLLOUT="primary", OPERATION=op,
                   CONFIRMATION=confirmation, ARM_CLIENT_ID="client", ARM_TENANT_ID="tenant",
                   ARM_SUBSCRIPTION_ID="sub", STATE_ACCOUNT="labstate123",
                   TF_VAR_unique_suffix="demolab", TF_VAR_ssh_public_key="ssh-rsa test",
                   TF_VAR_pg_admin_password="unit-test-only")
        env.update(options)
        return subprocess.run(["bash", "scripts/rollout.sh", "preflight"], cwd=ROOT,
                              env={**os.environ, **env}, capture_output=True).returncode

    def test_defaults_and_permissions(self):
        self.assertEqual(self.preflight(), 0)
        self.assertNotEqual(self.preflight(GITHUB_REF="refs/heads/other"), 0)
        self.assertNotEqual(self.preflight(STATE_ACCOUNT=""), 0)
        self.assertNotEqual(self.preflight("DESTROY"), 0)

    def test_postgres_only(self):
        self.assertNotEqual(self.preflight(TF_VAR_pg_admin_password=""), 0)
        self.assertEqual(self.preflight(ROLLOUT="foundation", TF_VAR_pg_admin_password=""), 0)
        self.assertEqual(self.preflight("SMOKE_TEST", TF_VAR_pg_admin_password=""), 0)
        root = ROOT / "environments/lab"
        config = "".join(p.read_text() for p in root.glob("*.tf"))
        self.assertNotIn("azurerm_mssql", config)
        self.assertNotIn('module "sql"', config)
        self.assertIn('resource "azurerm_postgresql_flexible_server" "writer"', config)
        self.assertIn('resource "azurerm_postgresql_flexible_server" "standby"', config)

    def test_change_confirmation(self):
        for op in ("APPLY", "BACKUP_RECONCILE"):
            self.assertNotEqual(self.preflight(op), 0)
            self.assertNotEqual(self.preflight(op, op+"-edge"), 0)
            self.assertEqual(self.preflight(op, op+"-primary"), 0)

    def test_security_gate(self):
        ok = dict(scan_complete=True, phases=["plan"], critical_count=0)
        check(ok, "plan")
        for bad in ({}, dict(ok, critical_count=1), dict(ok, phases=["source"]), dict(ok, scan_complete=False)):
            with self.assertRaises(SystemExit):
                check(bad, "plan")
