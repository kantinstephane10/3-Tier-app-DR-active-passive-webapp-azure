import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/check-plan.py'


def check(actions):
    plan = {'resource_changes': [{'address': f'aws_instance.r{i}', 'change': {'actions': a}} for i, a in enumerate(actions)]}
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / 'plan.json'
        path.write_text(json.dumps(plan))
        return subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True)


class CheckPlanTests(unittest.TestCase):
    def test_create_and_update_pass(self):
        self.assertEqual(check([['create'], ['update'], ['no-op']]).returncode, 0)

    def test_delete_is_blocked(self):
        result = check([['create'], ['delete']])
        self.assertEqual(result.returncode, 1)
        self.assertIn('aws_instance.r1', result.stdout)

    def test_replacement_is_blocked(self):
        self.assertEqual(check([['create', 'delete']]).returncode, 1)
        self.assertEqual(check([['delete', 'create']]).returncode, 1)


if __name__ == '__main__':
    unittest.main()


class RestoreOnlyTests(unittest.TestCase):
    def test_secondary_compute_and_traffic_blocked(self):
        for kind, after, expected in [
            ("azurerm_orchestrated_virtual_machine_scale_set", {"location": "centralus"}, 1),
            ("azurerm_linux_virtual_machine", {"location": "Central US"}, 1),
            ("azurerm_cdn_frontdoor_origin", {"name": "secondary", "enabled": True}, 1),
            ("azurerm_cdn_frontdoor_origin", {"name": "secondary", "enabled": False}, 0),
            ("azurerm_orchestrated_virtual_machine_scale_set", {"location": "eastus2"}, 0),
        ]:
            with self.subTest(kind=kind, after=after), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "plan.json"
                path.write_text(json.dumps({"resource_changes": [{
                    "type": kind, "address": kind + ".test",
                    "change": {"actions": ["create"], "after": after}
                }]}))
                result = subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True)
                self.assertEqual(result.returncode, expected)
