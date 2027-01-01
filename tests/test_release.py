import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from release import promote


class PromotionTests(unittest.TestCase):
    def setUp(self):
        self.new = "a" * 64
        self.old = "b" * 64
        self.uploads = []
        self.calls = []
        self.fail = False
        self.enterContext(
            patch.dict(os.environ, STORAGE="releaseaccount", PREFIX="test", PUBLIC_URL="https://test.example")
        )
        self.enterContext(patch.object(promote, "cli", side_effect=self.azure))

        response = self.enterContext(patch.object(promote, "urlopen"))
        response.return_value.__enter__.return_value.read.return_value = json.dumps(
            {"release": self.new, "status": "ok"}
        )

    def test_secondary_blocked_before_azure_access(self):
        with self.assertRaises(ValueError):
            promote.promote("secondary", self.new)
        promote.cli.assert_not_called()

    def azure(self, *args):
        if args[:2] == ("storage", "blob"):
            if args[2] == "exists":
                return '{"exists":true}'
            file = Path(args[args.index("--file") + 1])
            if args[2] == "download":
                file.write_text(self.old)
            else:
                self.uploads.append(file.read_text())
            return ""
        if args[:2] == ("vm", "list"):
            return json.dumps(
                [
                    {
                        "id": str(i),
                        "virtualMachineScaleSet": {"id": "/vmss-test-primary-app"},
                    }
                    for i in range(2)
                ]
            )
        vm = args[args.index("--ids") + 1]
        digest = args[-1].split()[-1]
        self.calls.append((vm, digest))
        if self.fail and vm == "1" and digest == self.new:
            return '{"value":[]}'
        return json.dumps({"value": [{"message": "HEALTHY " + digest}]})

    def test_promote_after_both_nodes(self):
        promote.promote("primary", self.new)
        self.assertEqual(self.calls, [("0", self.new), ("1", self.new)])
        self.assertEqual(self.uploads, [self.new])

    def test_rollback_entire_region(self):
        self.fail = True
        with self.assertRaises(RuntimeError):
            promote.promote("primary", self.new)
        self.assertEqual(self.calls[-2:], [("0", self.old), ("1", self.old)])
        self.assertEqual(self.uploads, [self.old])

    def test_malformed_digest_rejected(self):
        with self.assertRaises(ValueError):
            promote.promote("primary", "latest")
        self.assertFalse(self.calls)


class RestoreBoundary(unittest.TestCase):
    def test_restored_host_never_fetches_release(self):
        from release import install
        with patch.object(Path, "read_text", return_value="store vault primary"), patch.object(
            install, "urlopen"
        ) as metadata, patch.object(install, "fetch") as fetch:
            metadata.return_value.__enter__.return_value.read.return_value = b"centralus"
            with self.assertRaises(RuntimeError):
                install.activate()
            fetch.assert_not_called()

    def test_release_has_no_secondary_job(self):
        workflow = Path(".github/workflows/app-release.yml").read_text()
        self.assertNotIn("secondary", workflow)
        self.assertIn("REGION: primary", workflow)
