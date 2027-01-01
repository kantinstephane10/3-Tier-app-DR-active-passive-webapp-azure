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
            patch.dict(os.environ, STORAGE="releaseaccount", PREFIX="test")
        )
        self.enterContext(patch.object(promote, "cli", side_effect=self.azure))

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
                        "virtualMachineScaleSet": {"id": "/vmss-test-secondary-app"},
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
        promote.promote("secondary", self.new)
        self.assertEqual(self.calls, [("0", self.new), ("1", self.new)])
        self.assertEqual(self.uploads, [self.new])

    def test_rollback_entire_region(self):
        self.fail = True
        with self.assertRaises(RuntimeError):
            promote.promote("secondary", self.new)
        self.assertEqual(self.calls[-2:], [("0", self.old), ("1", self.old)])
        self.assertEqual(self.uploads, [self.old])

    def test_malformed_digest_rejected(self):
        with self.assertRaises(ValueError):
            promote.promote("secondary", "latest")
        self.assertFalse(self.calls)
