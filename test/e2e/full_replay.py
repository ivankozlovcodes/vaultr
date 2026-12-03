"""End-to-end verification of feedback bundle replay and universal panel state hooks."""
import json
import os
import tempfile
import time

from .harness import E2ECase
from .replay import replay_bundle


class ReplayE2E(E2ECase):
    """Feedback replay seeds panel payloads cleanly and every inspected panel answers its state hook without errors."""

    def test_quotas_replay_and_universal_panel_state_hooks(self):
        """seeded feedback bundle | ob-quotas renders replayed windows, screenshot is non-empty, and panel state hooks respond"""
        future = int((time.time() + 3600) * 1000)
        ui_tree = {
            "version": 1,
            "focused": {"space": "sp1", "tab": "tb1", "pane": "p1", "terminal": "remote-a/t1"},
            "layoutTree": {
                "id": "root",
                "type": "row",
                "effectiveShown": True,
                "children": [
                    {"id": "ob-quotas", "type": "block", "mod": "ob-quotas", "effectiveShown": True},
                ],
            },
            "panelPayloads": {
                "quotas": {
                    "remote-a": {
                        "at": 1700000000000,
                        "error": None,
                        "items": [
                            {
                                "id": "prov-alpha",
                                "name": "Alpha",
                                "plan": "Pro",
                                "state": "ok",
                                "windows": [
                                    {
                                        "id": "w-fast",
                                        "label": "Fast Pool",
                                        "remainingPct": 72,
                                        "usedPct": 28,
                                        "resetAt": future,
                                        "models": ["fast"],
                                    },
                                    {
                                        "id": "w-deep",
                                        "label": "Deep Pool",
                                        "remainingPct": 18,
                                        "usedPct": 82,
                                        "resetAt": future,
                                        "models": ["deep"],
                                    },
                                ],
                            }
                        ],
                    }
                }
            },
        }
        with tempfile.TemporaryDirectory(prefix="vaultr-replay-e2e-") as tmp:
            bundle = os.path.join(tmp, "2026-12-03_12-00-00-quota-check")
            os.makedirs(bundle)
            with open(os.path.join(bundle, "feedback.md"), "w", encoding="utf-8") as f:
                f.write("---\nstatus: \"New\"\n---\n\n# Feedback\n\nCheck replayed quota windows\n")
            with open(os.path.join(bundle, "ui-tree.json"), "w", encoding="utf-8") as f:
                json.dump(ui_tree, f)
            shot = os.path.join(tmp, "replayed.png")

            panels = ["ob-quotas", "ob-bookmarks", "ob-recent", "ob-search", "ob-props", "ob-status", "ob-pane"]
            res = replay_bundle(self.app, bundle, panels=panels, shot_path=shot)

            self.assertEqual(res["errors"], [])
            self.assertEqual(res["error_files"], [])
            self.assertIn("ob-quotas", res["seeded"])
            self.assertTrue(res["shot"] and os.path.getsize(res["shot"]) > 0)

            qstate = res["states"]["ob-quotas"]
            self.assertEqual(len(qstate["providers"]), 1)
            self.assertEqual(qstate["providers"][0]["id"], "prov-alpha")
            self.assertEqual([w["pctLeft"] for w in qstate["providers"][0]["windows"]], [72, 18])

            self.assertIn("items", res["states"]["ob-bookmarks"])
            self.assertIn("total", res["states"]["ob-recent"])
            self.assertIn("groups", res["states"]["ob-search"])
            self.assertIn("pinned", res["states"]["ob-props"])
            self.assertIn("counts", res["states"]["ob-status"])
            self.assertIn("pane", res["states"]["ob-pane"])
