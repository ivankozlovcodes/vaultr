"""mods/ob-status: the main-slot footer renders only the high-level agent overview."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import os
import unittest

ROOT = home_guard.ROOT
MAIN = os.path.join(ROOT, "mods", "ob-status", "main.js")


def read_main():
    with open(MAIN, encoding="utf-8") as f:
        return f.read()


class AgentOverview(unittest.TestCase):
    def setUp(self):
        self.src = read_main()

    def test_renders_human_readable_overview_labels(self):
        for label in ('"needs you"', '"need you"', " working", " done", " idle", '"0 active"'):
            self.assertIn(label, self.src)

    def test_filters_visible_agents_like_ob_agents_keeping_blocked(self):
        for sym in (
            "mainAgents(",
            "placedTerminals(",
            'normStatus(att) === "blocked"',
            "isMachineHidden(",
            "isSpaceHidden(",
            "isTabHidden(",
            "attentionCounts(",
        ):
            self.assertIn(sym, self.src)

    def test_no_key_hint_or_repo_clutter(self):
        for clutter in (" switch", " commands", "bindingFor", "chordLabel"):
            self.assertNotIn(clutter, self.src)

    def test_renders_vaultr_logo_gated_by_setting(self):
        self.assertIn("isLogoShown()", self.src)
        self.assertIn('id("vaultr-logo")', self.src)
        self.assertIn('icon("vaultr"', self.src)
        self.assertIn('run("ob-tabs.settings:appearance")', self.src)


class LogoAssets(unittest.TestCase):
    def test_readme_and_kit_logo_assets_are_present_and_maskless(self):
        for rel in ("kit/icons/vaultr.svg", "docs/logo-light.svg", "docs/logo-dark.svg"):
            path = os.path.join(ROOT, rel)
            self.assertTrue(os.path.isfile(path), f"missing {rel}")
            with open(path, encoding="utf-8") as f:
                svg = f.read()
            self.assertIn("<svg", svg)
            self.assertNotIn("<mask", svg)
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            readme = f.read()
        self.assertIn("docs/logo-dark.svg", readme)
        self.assertIn("docs/logo-light.svg", readme)


if __name__ == "__main__":
    unittest.main()
