"""mods/ob-agents: the left panel lists only main agents, the ones whose terminal sits in a pane of a tab. A background
agent (a terminal in no tab: an `hc run --bg` worker, a sub-agent) is left out; those belong to ob-outline. The filter
is a pure function in kit/agents.js (copied into the mod by kit/sync.sh), run here through node; main.js must use it for
the list it draws."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from node_stub import KIT_HELPERS_JS, run_module as run_node, local_imports

ROOT = home_guard.ROOT
MOD = os.path.join(ROOT, "mods", "ob-agents")
FILTER = os.path.join(ROOT, "kit", "agents.js")
MAIN = os.path.join(MOD, "main.js")

# Shaped like the live data: agents() entries (AgentInfo) and panes() entries (PaneInfo), trimmed to the fields used.
AGENTS = [
    {"address": "t3c", "pane": "p1", "tab": "tb1", "status": "working"},      # in a pane of tab 1: main
    {"address": "t3j", "pane": "", "tab": "tb9", "status": "idle"},            # tab with no pane: background
    {"address": "devbox/t22", "pane": "p5", "tab": "tb5", "status": "idle"},  # remote, in a pane: main
    {"address": "t9z", "pane": "", "tab": "tb1", "status": "done"},            # same tab as t3c but no pane: background
]
PANES = [
    {"pane": "p1", "terminal": "t3c", "tab": "tb1"},
    {"pane": "p2", "terminal": "t3w", "tab": "tb1"},       # a shell, not an agent
    {"pane": "p3", "terminal": None, "mod": "notes", "tab": "tb1"},  # a mod pane has no terminal
    {"pane": "p5", "terminal": "devbox/t22", "tab": "tb5"},
]


def filt(code_body, payload):
    url = "file://" + FILTER
    code = (f'import * as f from "{url}";\n'
            'let s = ""; process.stdin.setEncoding("utf8");\n'
            'for await (const c of process.stdin) s += c;\n'
            'const d = JSON.parse(s);\n'
            f'process.stdout.write(JSON.stringify(({code_body})(d)));\n')
    return run_node(code, payload)


class MainAgents(unittest.TestCase):
    def test_keeps_only_agents_whose_terminal_is_in_a_pane(self):
        got = filt("d => f.mainAgents(d.agents, f.placedTerminals(d.panes))", {"agents": AGENTS, "panes": PANES})
        self.assertEqual([a["address"] for a in got], ["t3c", "devbox/t22"])

    def test_keeps_the_order_it_was_given(self):
        agents = list(reversed(AGENTS))
        got = filt("d => f.mainAgents(d.agents, f.placedTerminals(d.panes))", {"agents": agents, "panes": PANES})
        self.assertEqual([a["address"] for a in got], ["devbox/t22", "t3c"])

    def test_a_pane_without_a_terminal_places_nothing(self):
        got = filt("d => [...f.placedTerminals(d.panes)]", {"agents": [], "panes": [PANES[2]]})
        self.assertEqual(got, [])

    def test_no_panes_means_no_main_agents(self):
        got = filt("d => f.mainAgents(d.agents, f.placedTerminals(d.panes))", {"agents": AGENTS, "panes": []})
        self.assertEqual(got, [])

    def test_a_background_agent_is_not_saved_by_the_same_tab(self):
        # t9z shares tab tb1 with t3c but has no pane of its own: only a pane places a terminal.
        got = filt("d => f.mainAgents(d.agents, f.placedTerminals(d.panes))", {"agents": [AGENTS[3]], "panes": PANES})
        self.assertEqual(got, [])


class Wiring(unittest.TestCase):
    def test_main_js_draws_only_the_filtered_list(self):
        with open(MAIN, encoding="utf-8") as f:
            src = f.read()
        # The mod imports the filter and filters the list it draws (the counts and the empty state follow that list).
        self.assertTrue('mainAgents' in src.split('from "./kit.js"')[0], "main.js must import mainAgents from ./kit.js")
        self.assertTrue("mainAgents(" in src, "main.js must filter agents() with mainAgents")
        self.assertFalse(os.path.exists(os.path.join(MOD, "filter.js")), "the filter moved to kit/agents.js")
        self.assertFalse("let list = agents()" in src, "the list must come from the filter, not agents()")
        self.assertFalse("const live = agents()" in src, "the header counts must use the filtered list")
        self.assertFalse("!agents().length" in src, "the empty state must use the filtered list")


class PanelNames(unittest.TestCase):
    """The Subagents panel is gone (Outline replaced it): no text a person reads may send them there."""
    def test_user_facing_text_names_outline_not_subagents(self):
        for mod, old in (("ob-agents", "listed in Subagents"), ("ob-props", "Open in Subagents"),
                         ("ob-sessions", "Open in Subagents"), ("ob-sessions", "all in Subagents")):
            with self.subTest(mod=mod):
                with open(os.path.join(ROOT, "mods", mod, "main.js"), encoding="utf-8") as f:
                    src = f.read()
                self.assertNotIn(old, src)
                self.assertIn("Outline", src)


def run_main(body, titles=None, records=None):
    """Import a copy of ob-agents/main.js in node with gpui/herdr stubbed and kit.js providing real cleanTitle plus
    sessionTitleOf backed by `titles` ({address: title})."""
    folder = tempfile.mkdtemp(prefix="ob-agents-main-")
    try:
        shutil.copy(os.path.join(MOD, "names.js"), os.path.join(folder, "names.js"))
        with open(MAIN, encoding="utf-8") as f:
            src = f.read()
        src = local_imports(src) + "\nexport { leadPanes, title };\n"
        Path(folder, "main.js").write_text(src, encoding="utf-8")
        Path(folder, "gpui-kit.js").write_text("export class View {}\nexport const div = () => null;\n", encoding="utf-8")
        Path(folder, "gpui-base.js").write_text(
            "export const v_flex = () => null;\nexport const h_flex = () => null;\n"
            "export const ScrollHandle = { new: () => ({}) };\nexport const Scrollbar = () => null;\n",
            encoding="utf-8",
        )
        herdr_fns = ["agents", "panes", "spaces", "terminals", "focused", "run", "theme", "props", "nextCommand", "settings", "setAgentOrder", "shared"]
        Path(folder, "herdr.js").write_text("".join(f"export const {n} = () => [];\n" for n in herdr_fns), encoding="utf-8")
        kit_stubs = ["S", "icon", "programIcon", "iconButton", "treeRow", "sectionHeader", "emptyState", "openMenu",
                     "statusMark", "needsYou", "normStatus", "takeFocus", "machineOf", "isBookmarked", "toggleBookmark",
                     "mainAgents", "placedTerminals", "normHidden", "isMachineHidden", "isSpaceHidden", "isTabHidden",
                     "getHidden", "isHidden", "hideItem", "unhideItem", "hiddenSummary",
                     "agentAttention", "effectiveStatus", "attentionRank", "attentionCounts", "isNeedsYou", "isDismissed", "dismissStamp",
                     "getDismissed", "setDismissed", "pruneDismissedNow", "terminalsByAddress", "hasMod",
                     "dismissedSet", "needsYouShown", "dismissNeedsYou", "restoreNeedsYou", "pruneDismissed"]
        Path(folder, "kit.js").write_text(
            'import { paneLabel } from "./names.js";\n'
            'export { cleanTitle, tabDisplayName } from "./names.js";\n'
            + "".join(f"export const {n} = () => null;\n" for n in kit_stubs)
            + f"const TITLES = {json.dumps(titles or {})};\n"
            + "export const sessionTitleOf = (addr) => TITLES[addr] ?? null;\n"
            + f"const RECORDS = {json.dumps(records or [])};\n"
            + "export const hasSessionOf = (addr) => RECORDS.includes(addr);\n"
            + "export const paneLabelOf = (p, tabName = '') => paneLabel(p, { sessionTitle: p?.terminal ? sessionTitleOf(p.terminal) : null, folder: p?.cwd, tabName });\n"
            + KIT_HELPERS_JS,
            encoding="utf-8",
        )
        code = (f'import * as M from "{Path(folder, "main.js").as_uri()}";\n'
                f'process.stdout.write(JSON.stringify((() => {{ {body} }})()));\n')
        return run_node(code)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


class LeadPaneSessionTitles(unittest.TestCase):
    """ob-agents names an unnamed or program-named tab by its lead pane's sessionTitleOf(), cleaned via cleanTitle."""

    def test_unnamed_or_program_named_tab_uses_session_title_even_on_wrapped_shell_pane(self):
        got = run_main(
            'const shellLead = { terminal: "t3c", title: "~/git/vaultr", program: { name: "zsh", shell: true } };'
            'const agentLead = { terminal: "t3d", title: "Claude Code", program: { name: "Claude Code", key: "claude", agent: true } };'
            'return ['
            '  M.title({ named: false, name: "1" }, shellLead),'
            '  M.title({ named: true, name: "Claude Code" }, agentLead),'
            '  M.title({ named: true, name: "release-prep" }, agentLead),'
            '];',
            {"t3c": "✦ Audit Session Sync", "t3d": "✳ Stack Rebuild"},
        )
        self.assertEqual(got, ["Audit Session Sync", "Stack Rebuild", "release-prep"])

    def test_terminal_title_is_ignored_when_the_agent_has_a_session_record(self):
        body = ('const lead = { terminal: "t9", title: "🟢 someone: Work", program: { name: "Claude Code", key: "claude", agent: true } };'
                'return M.title({ named: false, name: "1" }, lead);')
        self.assertEqual(run_main(body, {}, ["t9"]), "Claude Code")
        self.assertEqual(run_main(body, {}, []), "someone: Work")

    def test_live_title_fallback_cleans_leading_symbols_through_the_kit_namers(self):
        got = run_main(
            'const lead = { terminal: "t9", title: "✦ · Draft notes", program: { name: "Claude Code", key: "claude", agent: true } };'
            'return M.title({ named: false, name: "1" }, lead);',
            {},
        )
        self.assertEqual(got, "Draft notes")
        with open(MAIN, encoding="utf-8") as f:
            src = f.read()
        # The kit namers do the cleaning (tabDisplayName, through paneLabel and cleanTitle); main.js holds no copy.
        kit_imports = src.split('from "./kit.js"')[0]
        self.assertIn("sessionTitleOf", kit_imports)
        self.assertIn("tabDisplayName", kit_imports)

    def test_manual_pane_name_wins_in_agents_title(self):
        got = run_main(
            'const renamed = { name: "build-bot", terminal: "t9", title: "✦ · Draft notes", program: { name: "Claude Code", key: "claude", agent: true } };'
            'return ['
            '  M.title({ named: false, name: "1" }, renamed),'
            '  M.title({ named: true, name: "tester" }, renamed),'
            '];',
            {"t9": "Feed Title"},
        )
        self.assertEqual(got, ["build-bot", "build-bot"])

    def test_agent_pane_name_fallback_wins_in_agents_title(self):
        got = run_main(
            'const agentInfo = { pane_name: "review-bot", address: "t9", title: "✦ · Draft notes", program: { name: "Claude Code", key: "claude", agent: true } };'
            'return ['
            '  M.title({ named: false, name: "1" }, agentInfo),'
            '  M.title({ named: true, name: "tester" }, agentInfo),'
            '];',
            {"t9": "Feed Title"},
        )
        self.assertEqual(got, ["review-bot", "review-bot"])


class ScheduledAgentGrouping(unittest.TestCase):
    def test_scheduled_idle_agent_groups_under_working_while_blocked_stays_needs_you(self):
        with tempfile.TemporaryDirectory(prefix="ob-agents-sched-") as tmp:
            p = Path(tmp)
            kit_dir = Path(ROOT, "kit")
            for f in kit_dir.glob("*.js"):
                txt = f.read_text(encoding="utf-8")
                if f.name == "kit.js":
                    txt = local_imports(txt)
                (p / f.name).write_text(txt, encoding="utf-8")
            (p / "main.js").write_text(local_imports(Path(MAIN).read_text(encoding="utf-8")), encoding="utf-8")
            (p / "gpui-kit.js").write_text(
                "export class View {}\n"
                "const el = () => new Proxy(() => el(), { get: () => el });\n"
                "export const div = el, svg = el, image = el;\n",
                encoding="utf-8",
            )
            (p / "gpui-base.js").write_text(
                "const el = () => new Proxy(() => el(), { get: () => el });\n"
                "export const h_flex = el, v_flex = el;\n"
                "export const ScrollHandle = { new: () => ({ scroll_to_item() {} }) };\n"
                "export const Scrollbar = { vertical: el };\n",
                encoding="utf-8",
            )
            (p / "herdr.js").write_text(
                "const S = globalThis.__SCENARIO__;\n"
                "export const theme = () => ({});\n"
                "export const run = () => {};\n"
                "export const exec = async () => ({ code: 0, stdout: '' });\n"
                "export const openOverlay = () => {};\n"
                "export const closeOverlay = () => {};\n"
                "export const layout = () => ({});\n"
                "export const shared = (k) => (S.shared ?? {})[k];\n"
                "export const setShared = () => {};\n"
                "export const keys = () => [];\n"
                "export const spaces = () => S.spaces ?? [];\n"
                "export const agents = () => S.agents ?? [];\n"
                "export const terminals = () => S.terminals ?? [];\n"
                "export const panes = () => S.panes ?? [];\n"
                "export const focused = () => null;\n"
                "export const home = () => '/srv/home';\n"
                "export const appHome = () => '/app';\n"
                "export const readTextFile = async () => null;\n"
                "export const window = () => ({ platform: 'linux' });\n"
                "export const props = () => ({});\n"
                "export const nextCommand = () => new Promise(() => {});\n"
                "export const settings = () => ({ zoom: 1 });\n"
                "export const setAgentOrder = () => {};\n",
                encoding="utf-8",
            )
            scenario = {
                "agents": [
                    {"address": "t_cron", "pane": "p1", "tab": "tb1", "space": "sp1", "space_name": "work", "status": "idle", "seq": 1},
                    {"address": "t_idle", "pane": "p2", "tab": "tb2", "space": "sp1", "space_name": "work", "status": "idle", "seq": 2},
                    {"address": "t_blk", "pane": "p3", "tab": "tb3", "space": "sp1", "space_name": "work", "status": "blocked", "seq": 3},
                ],
                "panes": [
                    {"pane": "p1", "tab": "tb1", "terminal": "t_cron", "status": "idle"},
                    {"pane": "p2", "tab": "tb2", "terminal": "t_idle", "status": "idle"},
                    {"pane": "p3", "tab": "tb3", "terminal": "t_blk", "status": "blocked"},
                ],
                "terminals": [
                    {"address": "t_cron", "state": "live", "status": "idle"},
                    {"address": "t_idle", "state": "live", "status": "idle"},
                    {"address": "t_blk", "state": "live", "status": "blocked"},
                ],
                "spaces": [
                    {"id": "sp1", "name": "work", "tabs": [{"id": "tb1"}, {"id": "tb2"}, {"id": "tb3"}]},
                ],
                "shared": {
                    "ob.subagents": {
                        "v": 2,
                        "providers": {"alpha": {"id": "alpha", "name": "Alpha", "noun": "Alpha agent", "caps": ["title"]}},
                        "terms": {
                            "t_cron": {"provider": "alpha", "scheduled": 1},
                            "t_blk": {"provider": "alpha", "scheduled": 1},
                        },
                        "runs": [],
                        "subagents": [],
                    },
                },
            }
            code = (
                "globalThis.localStorage = { getItem: () => null, setItem: () => {} };\n"
                f"globalThis.__SCENARIO__ = {json.dumps(scenario)};\n"
                f"const {{ default: Agents }} = await import({json.dumps((p / 'main.js').as_uri())});\n"
                "const view = new Agents();\n"
                "view.init({}, { focus_handle: () => ({}), timer: { every() {} }, spawn() {} });\n"
                "const { groups } = view.listModel(Date.now(), false);\n"
                "console.log(JSON.stringify(groups.map((g) => ({ label: g.label, members: g.members.map((m) => [m.address, m.status]) }))));\n"
            )
            got = run_node(code)
            self.assertEqual(got, [
                {"label": "Needs you", "members": [["t_blk", "blocked"]]},
                {"label": "Working", "members": [["t_cron", "working"]]},
                {"label": "Idle", "members": [["t_idle", "idle"]]},
            ])


if __name__ == "__main__":
    unittest.main()
