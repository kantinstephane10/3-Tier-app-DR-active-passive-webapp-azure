import json
import os
import unittest
from unittest.mock import patch
from scripts import retire, recover


class Retirement(unittest.TestCase):
    def review(self, group="rg-kt-lab-primary", provider="Microsoft.Compute", scope="KEEP_VAULT", action="delete"):
        rid = f"/subscriptions/sub/resourceGroups/{group}/providers/{provider}/servers/one"
        plan = {"resource_changes": [{"address": "example.vm", "change": {"actions": [action], "before": {"id": rid}}}]}
        return retire.review(plan, "sub", "kt-lab", scope, "commit", "store")[0]

    def test_scope_binding(self):
        self.assertNotEqual(self.review(), self.review(scope="ALL_WORKLOAD"))
        self.assertNotEqual(self.review(), self.review(group="rg-kt-lab-secondary"))

    def test_forbidden_deletes(self):
        for args in ({"group": "rg-azure-dr-tfstate"}, {"provider": "Microsoft.RecoveryServices"}, {"action": "create"}):
            with self.assertRaises(ValueError):
                self.review(**args)


class Incident(unittest.TestCase):
    def run_op(self, mode, manifest, confirmation=None):
        with patch.dict(os.environ, PREFIX="kt-lab", SUFFIX="lab123", STAGING="stagedisks", EXPECTED_RELEASE="a"*64,
                        OPERATION=mode, MANIFEST=json.dumps(manifest), CONFIRM=confirmation or mode+" kt-lab PRIMARY-FENCED"):
            recover.main()

    def setUp(self):
        self.az = self.enterContext(patch.object(recover, "az", side_effect=self.reply))
        self.role = "None"
        self.origin = "Disabled"

    def reply(self, *args):
        def starts(command):
            return args[:len(command.split())] == tuple(command.split())
        if starts("afd origin show"):
            return {"enabledState": self.origin}
        if starts("storage account show"):
            return dict(location="centralus", allowBlobPublicAccess=False, id="storage")
        if starts("backup recoverypoint list"):
            return [{"name":"42"}]
        if starts("postgres"):
            return dict(replicationRole=self.role, state="Ready", fullyQualifiedDomainName="gp-lab123-standby.postgres.database.azure.com")
        if starts("network lb"):
            return dict(id="lb", frontendIPConfigurations=[dict(privateIPAddress="10.20.20.5")])
        if starts("network application-gateway"):
            return dict(id="gateway")
        if starts("afd profile"):
            return dict(frontDoorId="00000000-0000-0000-0000-000000000001")
        if starts("disk show"):
            return dict(id=args[-1], location="centralus", osType="Linux", diskState="Unattached")
        if starts("network nic show"):
            return dict(ipConfigurations=[dict(name="ipconfig1")])
        if starts("vm run-command"):
            return dict(value=[dict(message="RECOVERY_OK")])
        return {}

    def test_fencing(self):
        with self.assertRaises(ValueError):
            self.run_op("REBUILD", {"web1":"disk"}, "no")
        self.az.assert_not_called()
        self.origin = "Enabled"
        with self.assertRaises(ValueError):
            self.run_op("REBUILD", {"web1":"disk"})

    def test_replica_blocked(self):
        self.role = "AsyncReplica"
        with self.assertRaises(ValueError):
            self.run_op("REBUILD", {"app1":"disk"})

    def test_points_checked_before_restore(self):
        with self.assertRaises(ValueError):
            self.run_op("RESTORE_DISKS", {"app1":{"vm":"one","point":"42"}, "web1":{"vm":"two","point":"43"}})
        self.assertFalse(any("restore-disks" in c.args for c in self.az.call_args_list))
        self.run_op("RESTORE_DISKS", {"app1":{"vm":"one","point":"42"}})
        self.assertIn("--use-secondary-region", self.az.call_args.args)

    def test_rebuild_private_from_disks(self):
        self.run_op("REBUILD", {"web1":"webdisk", "app1":"appdisk"})
        creates = [c.args for c in self.az.call_args_list if c.args[:2] == ("vm", "create")]
        self.assertEqual([c[c.index("--attach-os-disk")+1] for c in creates], ["appdisk", "webdisk"])
        for c in creates:
            self.assertIn("--nics", c)
            self.assertNotIn("--image", c)
        self.assertFalse(any("origin" in c.args and "update" in c.args for c in self.az.call_args_list))
