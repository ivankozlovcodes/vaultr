"""test/run.py: which unit test files a change selects, what each tier runs, and that the e2e tiers stay out of the
unit suite but still load."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import glob
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import run as runner

TEST = os.path.join(home_guard.ROOT, "test")


def listed(*argv):
    out = io.StringIO()
    code = runner.main([*argv, "-n"], out=out)
    return code, out.getvalue().split()


class Selection(unittest.TestCase):
    """`quick`: a change picks the unit test files that mention what changed, plus the tree-wide guards."""

    @classmethod
    def setUpClass(cls):
        cls.texts = runner.read_tests()
        cls.kit = runner.kit_file_names()

    def pick(self, *paths):
        return runner.covering(paths, self.texts, self.kit)

    def test_a_mod_change_picks_that_mods_tests_and_the_guards(self):
        got = self.pick("mods/ob-quotas/quotas.js")
        self.assertIn("test_ob_quotas.py", got)
        for guard in runner.ALWAYS:
            self.assertIn(guard, got)
        self.assertNotIn("test_ob_graph.py", got)
        self.assertLess(len(got), len(self.texts))

    def test_a_provider_change_picks_the_provider_tests(self):
        got = self.pick("mods/ob-feed/providers/claude/scan.py")
        self.assertIn("test_provider_scan.py", got)
        self.assertIn("test_providers_pinned.py", got)

    def test_a_kit_change_or_a_kit_copy_picks_every_file(self):
        # Every ob-* mod holds a copy of every kit file, so nothing narrower is safe.
        everything = sorted(self.texts)
        self.assertEqual(self.pick("kit/fuzzy.js"), everything)
        self.assertEqual(self.pick("kit/icons/dot.svg"), everything)
        self.assertEqual(self.pick("mods/ob-graph/fuzzy.js"), everything)
        self.assertEqual(self.pick("mods/ob-graph/icons/dot.svg"), everything)
        self.assertEqual(self.pick("mods/ob-graph/sim.js", "kit/kit.js"), everything)

    def test_a_test_helper_change_picks_every_file(self):
        self.assertEqual(self.pick("test/home_guard.py"), sorted(self.texts))
        self.assertEqual(self.pick("test/fixtures/providers/pi/main.jsonl"), sorted(self.texts))

    def test_a_test_file_picks_itself(self):
        self.assertIn("test_layout.py", self.pick("test/test_layout.py"))
        self.assertNotIn("test_ob_graph.py", self.pick("test/test_layout.py"))

    def test_installer_layout_and_keys_pick_their_tests(self):
        self.assertIn("test_install.py", self.pick("install.sh"))
        self.assertIn("test_layout.py", self.pick("layouts/vaultr.json"))
        self.assertIn("test_keys.py", self.pick("keys/vaultr-keys.json"))

    def test_docs_pick_only_the_guards(self):
        self.assertEqual(self.pick("README.md", "docs/develop.md"), sorted(runner.ALWAYS))

    def test_an_e2e_change_picks_this_file(self):
        self.assertIn("test_run.py", self.pick("test/e2e/harness.py"))

    def test_a_mod_name_is_matched_whole(self):
        texts = {"test_a.py": 'MOD = "ob-tabs"', "test_b.py": 'MOD = "ob-tabs-old"', "test_c.py": "nothing"}
        self.assertEqual(runner.covering(["mods/ob-tabs/main.js"], texts, set()), ["test_a.py"])


class Tiers(unittest.TestCase):
    def test_unit_is_every_unit_test_file_and_nothing_from_e2e(self):
        code, got = listed("unit")
        self.assertEqual(code, 0)
        self.assertEqual(got, sorted(os.path.basename(p) for p in glob.glob(os.path.join(TEST, "test_*.py"))))
        self.assertIn("test_run.py", got)

    def test_the_e2e_tiers_split_by_file_name(self):
        _, quick = listed("e2e-quick")
        _, matrix = listed("e2e")
        _, full = listed("full")
        self.assertTrue(quick and all(m.startswith("e2e.quick_") for m in quick), quick)
        self.assertTrue(matrix and all(m.startswith("e2e.full_") for m in matrix), matrix)
        self.assertEqual(full, listed("unit")[1] + quick + matrix)

    def test_every_e2e_test_file_is_in_exactly_one_tier(self):
        # quick_*.py and full_*.py hold the tests; the other files are the harness, the page object and the explorer.
        tiered = {m.split(".")[1] + ".py" for m in listed("e2e-quick")[1] + listed("e2e")[1]}
        for path in glob.glob(os.path.join(TEST, "e2e", "*.py")):
            with open(path, encoding="utf-8") as f:
                has_tests = "    def test_" in f.read()
            self.assertEqual(os.path.basename(path) in tiered, has_tests, os.path.basename(path))

    def test_the_unit_suite_never_loads_e2e(self):
        # `python3 -m unittest discover -s test` loads test*.py in every package below test/: with a driver in the
        # environment, a file named test_*.py under e2e/ would turn the unit suite into a run on a real window.
        self.assertEqual(glob.glob(os.path.join(TEST, "e2e", "test*.py")), [])

    def test_names_narrow_a_tier(self):
        self.assertEqual(listed("unit", "ob_quotas", "layout")[1], ["test_layout.py", "test_ob_quotas.py"])
        self.assertEqual(listed("e2e", "hotkeys_unset")[1], ["e2e.full_hotkeys_unset"])
        out = io.StringIO()
        self.assertEqual(runner.main(["unit", "no_such_file"], out=out), 2)
        self.assertIn("no test file matches", out.getvalue())

    def test_an_e2e_tier_without_a_driver_stops_instead_of_skipping(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ):
            os.environ.pop(runner.DRIVER_ENV, None)
            for tier in ("e2e-quick", "e2e", "full"):
                self.assertEqual(runner.main([tier], out=out), 2, tier)
        self.assertIn(runner.DRIVER_ENV, out.getvalue())

    def test_the_e2e_files_load_and_skip_without_a_driver(self):
        # They are not part of the unit suite, so this is where a broken import in one of them shows.
        modules = listed("full")[1]
        modules = [m for m in modules if m.startswith("e2e.")]
        env = {k: v for k, v in os.environ.items() if k != runner.DRIVER_ENV}
        res = subprocess.run([sys.executable, "-m", "unittest", *modules], cwd=TEST, env=env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertRegex(res.stderr, r"OK \(skipped=\d+\)")
        self.assertNotIn("skipped=0", res.stderr)


class Running(unittest.TestCase):
    def run_files(self, files, pattern=None):
        with tempfile.TemporaryDirectory(dir=home_guard.TMP) as tmp:
            for name, body in files.items():
                with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                    f.write("import unittest\n\n\nclass T(unittest.TestCase):\n" + body)
            out = io.StringIO()
            with mock.patch.object(runner, "TEST", tmp):
                ok = runner.run_unit(sorted(files), 2, pattern, out=out)
        return ok, out.getvalue()

    def test_a_failing_file_fails_the_run_and_shows_its_output(self):
        ok, text = self.run_files({
            "test_good.py": "    def test_one(self):\n        pass\n",
            "test_bad.py": "    def test_two(self):\n        self.assertEqual(1, 2, 'the reason')\n",
        })
        self.assertFalse(ok)
        self.assertRegex(text, r"ok\s+test_good\.py\s+1 tests")
        self.assertRegex(text, r"FAIL\s+test_bad\.py")
        self.assertIn("the reason", text)
        self.assertIn("FAILED: test_bad.py (2 tests in 2 files", text)

    def test_passing_files_pass(self):
        ok, text = self.run_files({"test_good.py": "    def test_one(self):\n        pass\n"})
        self.assertTrue(ok)
        self.assertIn("ok (1 tests in 1 files", text)

    def test_a_resource_warning_fails_the_file(self):
        ok, text = self.run_files({
            "test_leak.py": "    def test_one(self):\n        import warnings\n        warnings.warn('left open', ResourceWarning)\n",
        })
        self.assertFalse(ok)
        self.assertRegex(text, r"FAIL\s+test_leak\.py")

    def test_k_that_matches_nothing_in_a_file_is_not_a_failure(self):
        ok, text = self.run_files({
            "test_a.py": "    def test_alpha(self):\n        pass\n",
            "test_b.py": "    def test_beta(self):\n        pass\n",
        }, pattern="alpha")
        self.assertTrue(ok, text)
        self.assertRegex(text, r"ok\s+test_a\.py\s+1 tests")
        self.assertNotIn("test_b.py", text)


if __name__ == "__main__":
    unittest.main()
