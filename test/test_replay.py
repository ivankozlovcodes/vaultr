"""Unit tests for test/e2e/replay.py bundle loading and payload normalization (no Herdr window needed)."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import json
import os
import tempfile
import unittest

from e2e import replay


class ReplayUnitTests(unittest.TestCase):
    def test_load_bundle_and_infer_active_panels(self):
        with tempfile.TemporaryDirectory(dir=home_guard.TMP) as tmp:
            with open(os.path.join(tmp, "feedback.md"), "w", encoding="utf-8") as f:
                f.write("---\nstatus: \"New\"\n---\n\n# Feedback\n\nBroken panel\n")
            tree = {
                "layoutTree": {
                    "id": "root",
                    "type": "row",
                    "effectiveShown": True,
                    "children": [
                        {"id": "ob-quotas", "type": "block", "mod": "ob-quotas", "effectiveShown": True},
                        {"id": "ob-props", "type": "block", "mod": "ob-props", "effectiveShown": False},
                        {"id": "ob-sessions", "type": "block", "mod": "ob-sessions", "effectiveShown": True},
                    ],
                },
                "panelPayloads": {
                    "quotas": {
                        "host-a": {"at": 1000, "error": None, "items": [{"id": "p1", "state": "ok", "windows": []}]},
                    }
                },
            }
            with open(os.path.join(tmp, "ui-tree.json"), "w", encoding="utf-8") as f:
                json.dump(tree, f)

            loaded = replay.load_bundle(tmp)
            self.assertIn("Broken panel", loaded["feedback_md"])
            self.assertEqual(replay.infer_active_panels(loaded["ui_tree"]), ["ob-quotas", "ob-sessions"])
            quotas = replay.extract_quotas_payload(loaded["ui_tree"])
            self.assertIn("host-a", quotas)

    def test_normalize_quotas_for_sandbox_stamps_ttl_and_maps_local(self):
        raw = {
            "host-a": {"at": 1000, "error": None, "items": [{"id": "p1", "state": "ok", "windows": []}]},
            "host-b": {"at": 2000, "error": None, "items": [{"id": "p2", "state": "ok", "windows": []}]},
        }
        norm = replay.normalize_quotas_for_sandbox(raw, now_ms=999999, preferred_machine="host-b")
        self.assertEqual(norm["host-a"]["at"], 999999)
        self.assertEqual(norm["host-b"]["at"], 999999)
        self.assertEqual(norm["local"]["items"][0]["id"], "p2")
        self.assertEqual(norm["local"]["at"], 999999)

    def test_write_replay_fixture_rejects_traversal_and_writes_json(self):
        with tempfile.TemporaryDirectory(dir=home_guard.TMP) as tmp:
            with self.assertRaises(ValueError):
                replay.write_replay_fixture(tmp, "../escape.json", {})
            with self.assertRaises(ValueError):
                replay.write_replay_fixture(tmp, "bad.txt", {})
            path = replay.write_replay_fixture(tmp, "quotas.json", {"local": {"items": []}})
            self.assertTrue(os.path.isfile(path))
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"local": {"items": []}})


if __name__ == "__main__":
    unittest.main()
