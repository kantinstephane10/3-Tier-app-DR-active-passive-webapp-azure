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
                   TF_VAR_sql_admin_login="group", TF_VAR_sql_admin_object_id="group-id")
        env.update(options)
        return subprocess.run(["bash", "scripts/rollout.sh", "preflight"], cwd=ROOT,
                              env={**os.environ, **env}, capture_output=True).returncode

    def test_defaults_and_permissions(self):
        self.assertEqual(self.preflight(), 0)
        self.assertNotEqual(self.preflight(GITHUB_REF="refs/heads/other"), 0)
        self.assertNotEqual(self.preflight(STATE_ACCOUNT=""), 0)
        self.assertNotEqual(self.preflight("DESTROY"), 0)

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
