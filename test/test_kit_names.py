"""kit/names.js: one naming rule for panes (paneLabel) and the folder shortening it uses. Pure functions, run under
node (no Herdr or gpui imports). A pane is named for what it runs: an agent by its session title (else its program),
a shell by its folder, a mod by its panel's name. A label never equals the tab's name when a better one exists."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from node_stub import call_module

ROOT = home_guard.ROOT
MODULE = os.path.join(ROOT, "kit", "names.js")
NODE = shutil.which("node")
CLAUDE = {"name": "Claude Code", "agent": True}
SHELL = {"name": "zsh", "shell": True}


def run_node(body):
    return call_module(MODULE, "N", body)


def label(pane, ctx=None):
    return run_node(f'return N.paneLabel({json.dumps(pane)}, {json.dumps(ctx or {})});')


def short(folder, home="/fixture/user"):
    return run_node(f'return N.shortFolder({json.dumps(folder)}, {json.dumps(home)});')


def clean(s):
    return run_node(f'return N.cleanTitle({json.dumps(s)});')


@unittest.skipUnless(NODE, "node is not installed")
class AgentPane(unittest.TestCase):
    def test_an_agent_with_a_session_title_is_named_by_the_title(self):
        self.assertEqual(label({"program": CLAUDE}, {"sessionTitle": "herdr-trials", "home": "/fixture/user"}), "herdr-trials")

    def test_an_agent_without_a_title_is_named_by_its_program(self):
        self.assertEqual(label({"program": CLAUDE}, {"home": "/fixture/user"}), "Claude Code")
        self.assertEqual(label({"program": CLAUDE}, {"sessionTitle": "  ", "home": "/fixture/user"}), "Claude Code")

    def test_a_pi_agent_with_a_session_name_uses_it(self):
        self.assertEqual(label({"program": {"name": "pi", "agent": True}}, {"sessionTitle": "vaultr panes"}), "vaultr panes")

    def test_the_agent_kind_can_be_given_by_kind_or_by_program(self):
        self.assertEqual(label({"kind": "agent", "program": CLAUDE}, {"sessionTitle": "x"}), "x")

    def test_the_title_is_trimmed(self):
        self.assertEqual(label({"program": CLAUDE}, {"sessionTitle": "  herdr-trials \n"}), "herdr-trials")


@unittest.skipUnless(NODE, "node is not installed")
class ShellPane(unittest.TestCase):
    def test_a_shell_is_named_by_its_folder_with_home_shortened(self):
        self.assertEqual(label({"program": SHELL}, {"folder": "/fixture/user/git/vaultr", "home": "/fixture/user"}), "~/git/vaultr")

    def test_home_itself_is_tilde(self):
        self.assertEqual(short("/fixture/user", "/fixture/user"), "~")

    def test_a_folder_outside_home_is_kept_whole_when_short(self):
        self.assertEqual(short("/etc/nginx"), "/etc/nginx")

    def test_a_long_folder_keeps_only_its_last_two_parts(self):
        self.assertEqual(short("/fixture/user/vault/2 Projects/vaultr"), "…/2 Projects/vaultr")

    def test_a_trailing_slash_is_dropped(self):
        self.assertEqual(short("/fixture/user/git/vaultr/"), "~/git/vaultr")

    def test_a_shell_with_no_folder_is_named_by_its_program(self):
        self.assertEqual(label({"program": SHELL}, {"home": "/fixture/user"}), "zsh")

    def test_a_shell_falls_back_to_the_folder_from_the_pane_cwd(self):
        self.assertEqual(label({"program": SHELL, "cwd": "/fixture/user/git/vaultr"}, {"home": "/fixture/user"}), "~/git/vaultr")


@unittest.skipUnless(NODE, "node is not installed")
class ModPane(unittest.TestCase):
    def test_a_mod_pane_is_named_by_its_panel(self):
        self.assertEqual(label({"kind": "mod", "mod": "ob-outline"}, {"panelName": "Outline"}), "Outline")

    def test_a_mod_pane_with_no_panel_name_uses_the_mod_name(self):
        self.assertEqual(label({"kind": "mod", "mod": "ob-notes"}), "ob-notes")

    def test_a_mod_pane_ignores_a_session_title(self):
        self.assertEqual(label({"kind": "mod", "mod": "ob-notes"}, {"panelName": "Notes", "sessionTitle": "x"}), "Notes")


@unittest.skipUnless(NODE, "node is not installed")
class OtherPanes(unittest.TestCase):
    def test_a_program_that_is_neither_agent_nor_shell_is_named_by_its_program(self):
        self.assertEqual(label({"program": {"name": "htop"}}, {"folder": "/fixture/user"}), "htop")

    def test_a_pane_with_nothing_to_go_by_is_named_terminal(self):
        self.assertEqual(label({}), "Terminal")


@unittest.skipUnless(NODE, "node is not installed")
class NeverTheTabName(unittest.TestCase):
    def test_an_agent_titled_as_its_tab_is_named_by_its_program_instead(self):
        # The tab is named after its first program, and the session title happens to match it: the pane must not repeat it.
        self.assertEqual(label({"program": CLAUDE}, {"sessionTitle": "herdr-trials", "tabName": "herdr-trials"}), "Claude Code")

    def test_a_shell_whose_folder_is_the_tab_name_is_still_named_by_the_folder_when_that_differs(self):
        self.assertEqual(label({"program": SHELL}, {"folder": "/fixture/user/git/vaultr", "home": "/fixture/user", "tabName": "Claude Code"}), "~/git/vaultr")

    def test_when_every_candidate_is_the_tab_name_the_first_is_kept(self):
        self.assertEqual(label({"program": CLAUDE}, {"tabName": "Claude Code"}), "Claude Code")

    def test_the_label_never_equals_the_tab_name_when_a_better_one_exists(self):
        cases = [
            ({"program": CLAUDE}, {"sessionTitle": "herdr-trials"}),
            ({"program": SHELL}, {"folder": "/fixture/user/git/vaultr", "home": "/fixture/user"}),
            ({"kind": "mod", "mod": "ob-notes"}, {"panelName": "Notes"}),
        ]
        for pane, ctx in cases:
            tab = "Claude Code"
            self.assertNotEqual(label(pane, {**ctx, "tabName": tab}), tab, (pane, ctx))


@unittest.skipUnless(NODE, "node is not installed")
class Secondary(unittest.TestCase):
    """A tab row that stands for its only pane shows the pane's label under its name, when the two differ."""

    def secondary(self, tab, pane):
        return run_node(f'return N.paneSecondary({json.dumps(tab)}, {json.dumps(pane)});')

    def test_the_pane_label_shows_when_it_differs_from_the_tab_name(self):
        self.assertEqual(self.secondary("1", "herdr-trials"), "herdr-trials")

    def test_nothing_shows_when_the_pane_label_is_the_tab_name(self):
        self.assertIsNone(self.secondary("Claude Code", "Claude Code"))

    def test_nothing_shows_for_an_empty_pane_label(self):
        self.assertIsNone(self.secondary("1", ""))
        self.assertIsNone(self.secondary("1", None))

    def test_the_comparison_ignores_surrounding_spaces(self):
        self.assertIsNone(self.secondary(" vaultr ", "vaultr"))


@unittest.skipUnless(NODE, "node is not installed")
class Exports(unittest.TestCase):
    def test_kit_re_exports_the_naming_rule_like_the_agent_helpers(self):
        with open(os.path.join(ROOT, "kit", "kit.js"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn('from "./names.js"', text)
        self.assertIn("paneLabel", text)
        self.assertIn("cleanTitle", text)

    def test_sync_copies_names_js_into_every_mod(self):
        with open(os.path.join(ROOT, "kit", "names.js"), encoding="utf-8") as f:
            want = f.read()
        mods_root = os.path.join(ROOT, "mods")
        targets = [
            name for name in sorted(os.listdir(mods_root))
            if os.path.isdir(os.path.join(mods_root, name)) and name.startswith("ob-") and name != "ob-probe"
        ]
        self.assertTrue(targets)
        for name in targets:
            with open(os.path.join(mods_root, name, "names.js"), encoding="utf-8") as f:
                self.assertEqual(f.read(), want, name)
        with tempfile.TemporaryDirectory(prefix="names-sync-") as home:
            shutil.copytree(os.path.join(ROOT, "kit"), os.path.join(home, "kit"))
            os.makedirs(os.path.join(home, "mods", "ob-sample"))
            os.makedirs(os.path.join(home, "mods", "ob-stale"))
            with open(os.path.join(home, "mods", "ob-stale", "names.js"), "w", encoding="utf-8") as f:
                f.write("stale")
            os.makedirs(os.path.join(home, "mods", "ob-probe"))
            res = subprocess.run(
                ["sh", os.path.join(home, "kit", "sync.sh"), home],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            for name in ("ob-sample", "ob-stale"):
                with open(os.path.join(home, "mods", name, "names.js"), encoding="utf-8") as f:
                    self.assertEqual(f.read(), want, name)
            self.assertFalse(os.path.exists(os.path.join(home, "mods", "ob-probe", "names.js")))


@unittest.skipUnless(NODE, "node is not installed")
class CleanTitleAndWrappedAgent(unittest.TestCase):
    def test_clean_title_trims_and_drops_leading_symbols_while_keeping_words_and_paths(self):
        self.assertEqual(run_node("return N.cleanTitle.length;"), 1)
        cases = [
            ("🟢 Refactor Graph Layout", "Refactor Graph Layout"),
            ("⠋ · Audit Session Sync", "Audit Session Sync"),
            ("⠋ Working on tests", "Working on tests"),
            ("● claude", "claude"),
            ("$ make test", "make test"),
            ("— Build Bundle", "Build Bundle"),
            ("🟢 Working · Refactor Graph Layout", "Working · Refactor Graph Layout"),
            ("Idle: Audit Session Sync", "Idle: Audit Session Sync"),
            ("~/git/vaultr", "~/git/vaultr"),
            ("/usr/local/bin", "/usr/local/bin"),
            ("~", "~"),
            ("/", "/"),
            ("  plain session title  ", "plain session title"),
            ("🟢 ", ""),
            ("", ""),
            (None, ""),
        ]
        for raw, want in cases:
            with self.subTest(raw=raw):
                self.assertEqual(clean(raw), want)

    def test_clean_title_preserves_leading_brackets_quotes_and_hashes(self):
        cases = [
            ("(venv) user@host", "(venv) user@host"),
            ("[main] project", "[main] project"),
            ("{dev} api", "{dev} api"),
            ('"quoted" title', '"quoted" title'),
            ("'quoted' title", "'quoted' title"),
            ("#123 fix", "#123 fix"),
            ("🟢 (venv) user@host", "(venv) user@host"),
            ("⠋ [main] project", "[main] project"),
            ('● "quoted" title', '"quoted" title'),
            (") stray close", "stray close"),
        ]
        for raw, want in cases:
            with self.subTest(raw=raw):
                self.assertEqual(clean(raw), want)

    def test_symbol_only_session_titles_clean_empty_and_fall_back(self):
        for raw in ("⠋", "...", "()", "[]", '""', "#", "###", "🟢 ()"):
            with self.subTest(raw=raw):
                self.assertEqual(clean(raw), "")
                self.assertEqual(
                    label({"program": CLAUDE}, {"sessionTitle": raw, "home": "/fixture/user"}),
                    "Claude Code",
                )
                self.assertEqual(
                    label({"program": SHELL, "cwd": "/fixture/user/git/vaultr"}, {"sessionTitle": raw, "home": "/fixture/user"}),
                    "~/git/vaultr",
                )
                self.assertEqual(label({}, {"sessionTitle": raw}), "Terminal")

    def test_shell_wrapped_agent_pane_uses_session_title(self):
        self.assertEqual(
            label(
                {"program": SHELL, "cwd": "/fixture/user"},
                {"sessionTitle": "🟢 Audit Session Sync", "home": "/fixture/user"},
            ),
            "Audit Session Sync",
        )

    def test_ob_pane_uses_paneLabelOf_instead_of_legacy_paneName(self):
        with open(os.path.join(ROOT, "mods", "ob-pane", "main.js"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("paneLabelOf(", src)
        self.assertNotIn("paneName(", src)


@unittest.skipUnless(NODE, "node is not installed")
class ManualRenameAndLiveTitles(unittest.TestCase):
    def test_manual_pane_name_wins_over_session_title_live_title_program_and_tab_name(self):
        self.assertEqual(
            label(
                {"name": "worker-1", "title": "🛠️ Refactor Engine", "program": CLAUDE},
                {"sessionTitle": "sample-session", "tabName": "worker-1"},
            ),
            "worker-1",
        )
        self.assertEqual(
            label({"name": "  scratch  ", "program": SHELL, "cwd": "/fixture/user/git/vaultr"}, {"home": "/fixture/user"}),
            "scratch",
        )

    def test_agent_info_pane_name_and_literal_terminal_manual_name_are_honored(self):
        self.assertEqual(
            label(
                {"pane_name": "worker-2", "title": "🛠️ Refactor Engine", "program": CLAUDE},
                {"sessionTitle": "sample-session", "tabName": "worker-2"},
            ),
            "worker-2",
        )
        got = run_node("""
            return [
                N.tabDisplayName({ named: false, name: "1" }, { pane_name: "worker-2", program: { name: "Claude Code", agent: true } }, {}),
                N.tabDisplayName({ named: false, name: "1" }, { name: "Terminal", program: { name: "zsh", shell: true } }, {}),
            ];
        """)
        self.assertEqual(got, ["worker-2", "Terminal"])

    def test_agent_uses_cleaned_live_terminal_title_before_program_fallback(self):
        self.assertEqual(
            label({"title": "🛠️ MAIN · vaultr", "program": CLAUDE}),
            "MAIN · vaultr",
        )
        # Provider sessionTitle still beats live terminal title when both exist.
        self.assertEqual(
            label({"title": "🛠️ live task", "program": CLAUDE}, {"sessionTitle": "session-title"}),
            "session-title",
        )

    def test_agent_ignores_non_telling_terminal_titles_and_falls_back_to_program(self):
        for raw in ("~/git/vaultr", "/tmp/work", "user@box: ~", "Claude Code", "claude", "🟢 "):
            with self.subTest(raw=raw):
                self.assertEqual(
                    label({"title": raw, "program": {"name": "Claude Code", "key": "claude", "agent": True}}),
                    "Claude Code",
                )

    def test_tab_display_name_respects_manual_tab_rename_and_falls_back_to_lead_pane_title(self):
        got = run_node("""
            const agent = { title: "🛠️ Execute Migration", program: { name: "Claude Code", key: "claude", agent: true } };
            const renamedPane = { name: "custom-pane", title: "🛠️ Execute Migration", program: { name: "Claude Code", key: "claude", agent: true } };
            return [
                N.tabDisplayName({ named: true, name: "tester" }, agent, {}),
                N.tabDisplayName({ named: false, name: "1" }, agent, {}),
                N.tabDisplayName({ named: true, name: "Claude Code" }, agent, {}),
                N.tabDisplayName({ named: false, name: "1" }, renamedPane, {}),
                N.tabDisplayName({ named: true, name: "tester" }, renamedPane, {}),
                N.tabDisplayName({ named: false, name: "1" }, agent, { sessionTitle: "✦ Feed Title" }),
            ];
        """)
        self.assertEqual(
            got,
            ["tester", "Execute Migration", "Execute Migration", "custom-pane", "tester", "Feed Title"],
        )


@unittest.skipUnless(NODE, "node is not installed")
class TerminalTitleIsALastResort(unittest.TestCase):
    """The terminal title is written by whatever runs in the terminal (often a personal title script), so it names an
    agent only when the agent has no session record at all, and only when it reads like a title."""

    def test_agent_with_a_session_record_is_never_named_from_the_terminal_title(self):
        # A session record without a title yet: the program's name, not the terminal title.
        self.assertEqual(
            label({"title": "🛠️ Refactor Engine", "program": CLAUDE}, {"hasSession": True}),
            "Claude Code",
        )
        self.assertEqual(
            label({"title": "🛠️ Refactor Engine", "program": CLAUDE}, {"hasSession": True, "sessionTitle": "feed"}),
            "feed",
        )
        # No session record: the terminal title is still the fallback.
        self.assertEqual(label({"title": "🛠️ Refactor Engine", "program": CLAUDE}, {"hasSession": False}), "Refactor Engine")
        self.assertEqual(label({"title": "🛠️ Refactor Engine", "program": CLAUDE}), "Refactor Engine")

    def test_titles_that_do_not_read_like_a_title_are_not_telling(self):
        for raw in ("🟢 0: 0", "0", "12:30", "a: b", "someone: /fixture/u", "bash in ~/git", "run C:\\tmp"):
            with self.subTest(raw=raw):
                self.assertEqual(label({"title": raw, "program": CLAUDE}), "Claude Code")
                self.assertEqual(run_node(f'return N.tellingTitle({json.dumps(raw)}, null);'), "")

    def test_live_title_helper_respects_the_session_record(self):
        got = run_node("""
            const t = { title: "🛠️ Execute Migration", program: { name: "Claude Code", key: "claude", agent: true } };
            return [N.liveTitle(t, false), N.liveTitle(t, true), N.liveTitle({ title: "🟢 0: 0" }, false), N.liveTitle(null, false)];
        """)
        self.assertEqual(got, ["Execute Migration", "", "", ""])

    def test_tab_display_name_skips_the_terminal_title_when_a_session_record_exists(self):
        got = run_node("""
            const agent = { title: "🟢 someone: Work", program: { name: "Claude Code", key: "claude", agent: true } };
            return [
                N.tabDisplayName({ named: false, name: "1" }, agent, { hasSession: true }),
                N.tabDisplayName({ named: false, name: "1" }, agent, {}),
            ];
        """)
        self.assertEqual(got, ["Claude Code", "someone: Work"])

    def test_panels_do_not_read_raw_terminal_titles_for_child_labels(self):
        for rel in (("ob-outline", "main.js"), ("ob-graph", "main.js"), ("ob-switcher", "main.js")):
            with self.subTest(rel=rel):
                with open(os.path.join(ROOT, "mods", *rel), encoding="utf-8") as f:
                    src = f.read()
                self.assertIn("liveTitleOf(", src)
                for raw in ("|| k?.title", "|| k.title", "|| t.title"):
                    self.assertNotIn(raw, src)


if __name__ == "__main__":
    unittest.main()
