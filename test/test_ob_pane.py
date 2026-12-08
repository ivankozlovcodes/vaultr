"""mods/ob-pane Detach: which pane headers show the Detach button, and what it runs (pure: detach.js, run under
node). Detach is Herdr's terminal.park: the pane goes away, the program keeps running in the background. The header
and the menu are wired to it in main.js (checked on the source: the header is built from live Herdr lists)."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import json
import shutil
import subprocess
import unittest
from pathlib import Path
import tempfile
from node_stub import local_imports, run_module

ROOT = home_guard.ROOT
DETACH = Path(ROOT, "mods", "ob-pane", "detach.js")
PROMPT = Path(ROOT, "mods", "ob-pane", "prompt.js")
PROVIDER = Path(ROOT, "kit", "provider.js")
LAYOUT = Path(ROOT, "layouts", "vaultr.json")
MAIN = Path(ROOT, "mods", "ob-pane", "main.js")
NODE = shutil.which("node")


def run_detach(body):
    """Import detach.js in node, run `body` (JS using the exports as D), return the JSON it prints."""
    src = f'import * as D from "{DETACH.as_uri()}";\nconsole.log(JSON.stringify((() => {{ {body} }})()));'
    out = subprocess.run([NODE, "--input-type=module", "-e", src], capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise AssertionError(out.stderr.strip().splitlines()[-1] if out.stderr.strip() else "node failed")
    return json.loads(out.stdout)


def run_prompt(body):
    """Import prompt.js and kit/provider.js in node, run `body` (exports as P and makeProvider), return JSON."""
    src = (
        f'import * as P from "{PROMPT.as_uri()}";\n'
        f'import {{ makeProvider }} from "{PROVIDER.as_uri()}";\n'
        f'console.log(JSON.stringify((() => {{ {body} }})()));'
    )
    out = subprocess.run([NODE, "--input-type=module", "-e", src], capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise AssertionError(out.stderr.strip().splitlines()[-1] if out.stderr.strip() else "node failed")
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "node is not installed: the detach tests are skipped")
class ChildTerminal(unittest.TestCase):
    def test_a_terminal_with_a_parent_is_a_child(self):
        self.assertTrue(run_detach('return D.isChildTerminal({ address: "t9", parent: "t1" });'))

    def test_a_plain_session_is_not(self):
        r = run_detach('return [D.isChildTerminal({ address: "t1" }), D.isChildTerminal({ address: "t1", parent: "" }),'
                       ' D.isChildTerminal(null), D.isChildTerminal(undefined)];')
        self.assertEqual(r, [False, False, False, False])


@unittest.skipUnless(NODE, "node is not installed: the detach tests are skipped")
class DetachItem(unittest.TestCase):
    def test_the_menu_item_parks_the_terminal(self):
        r = run_detach('return D.detachItem("box/t9");')
        self.assertEqual(r, {"label": "Detach to background", "icon": "win-min", "command": "terminal.park", "args": {"terminal": "box/t9"}})

    def test_the_icon_is_shipped_and_the_tip_says_it_keeps_running(self):
        self.assertTrue(Path(ROOT, "kit", "icons", run_detach("return D.DETACH_ICON;") + ".svg").is_file())
        self.assertEqual(run_detach("return D.DETACH_TIP;"), "Detach to background (leaves terminal running)")


class Wiring(unittest.TestCase):
    def setUp(self):
        with open(MAIN, encoding="utf-8") as f:
            self.src = f.read()

    def test_the_header_of_a_child_terminal_shows_detach_also_when_not_hovered(self):
        head = self.src[self.src.index("  header(cx, zenActive"):]
        block = head[head.index("if (addr && isChildTerminal("):head.index("if (!addr || this.hovered)")]
        self.assertNotIn("this.hovered", block)
        self.assertIn('run("terminal.park", { terminal: addr })', block)
        self.assertIn('.child("Detach")', block)
        self.assertIn(".tooltip(DETACH_TIP)", block)
        self.assertNotIn("pane.close", block)

    def test_the_more_menu_offers_detach_right_above_close_pane(self):
        menu = self.src[self.src.index("  moreMenu(x) {"):self.src.index("  render(cx) {")]
        lines = [ln.strip() for ln in menu.splitlines()]
        at = lines.index("detachItem(addr),")
        self.assertTrue(lines[at + 1].startswith('{ label: "Close pane"'))

    def test_the_more_menu_offers_rename_pane_for_terminal_and_mod_panes(self):
        menu = self.src[self.src.index("  moreMenu(x) {"):self.src.index("  render(cx) {")]
        self.assertEqual(menu.count('command: "pane.rename", args: { pane: p.pane }'), 2)
        self.assertIn('label: "Rename pane…"', menu)

    def test_layout_sets_two_row_pane_header_height_56(self):
        with open(LAYOUT, encoding="utf-8") as f:
            tree = json.load(f)

        def find_node(n, nid):
            if not isinstance(n, dict):
                return None
            if n.get("id") == nid:
                return n
            for c in n.get("children") or []:
                hit = find_node(c, nid)
                if hit:
                    return hit
            return None

        main_node = find_node(tree, "ob-main")
        self.assertIsNotNone(main_node)
        hdr = main_node["content"]["pane"]["header"]
        self.assertEqual(hdr["content"]["mod"], "ob-pane")
        self.assertEqual(hdr["height"], 56)

    def test_header_wires_sticky_prompt_and_history_dialog(self):
        with open(PROMPT, encoding="utf-8") as f:
            prompt_src = f.read()
        self.assertIn("provider.session(addr)", self.src)
        self.assertIn("isChildTerminalOf(tm, addr)", self.src)
        self.assertIn('provider.of(sess)?.can("prompts")', self.src)
        self.assertIn("latestPrompt(sess)", self.src)
        self.assertIn("session?.prompts", prompt_src)
        self.assertNotRegex(prompt_src, r"(?:\?\.|\.)turns\b")
        self.assertIn(".track_scroll(this.scroll)", self.src)
        self.assertIn('mod: "ob-pane"', self.src)
        self.assertIn('kind: "dialog"', self.src)


@unittest.skipUnless(NODE, "node is not installed: the prompt tests are skipped")
class PromptLogic(unittest.TestCase):
    def test_missing_or_empty_returns_empty_and_null(self):
        r = run_prompt("""
            return {
              turnsMissing: P.promptTurns(null),
              latestMissing: P.latestPrompt(null),
              latestEmpty: P.latestPrompt({ prompts: [{ text: "  " }, null] }),
            };
        """)
        self.assertEqual(r, {"turnsMissing": [], "latestMissing": None, "latestEmpty": None})

    def test_latest_prompt_reverses_history_and_falls_back_full_to_text(self):
        r = run_prompt(r"""
            const sess = { prompts: [
              { text: "first", ts: "2026-11-17T01:00:00Z" },
              { step: 4, text: "second line", full: "second line\nwith details", ts: "2026-11-17T02:00:00Z" },
            ] };
            return P.latestPrompt(sess);
        """)
        self.assertEqual(r["text"], "second line")
        self.assertEqual(r["full"], "second line\nwith details")
        self.assertEqual(r["step"], 4)
        self.assertEqual(r["count"], 2)
        self.assertEqual([x["text"] for x in r["history"]], ["second line", "first"])
        self.assertEqual(r["history"][1]["full"], "first")

    def test_v2_provider_facade_gates_prompts_by_capability(self):
        r = run_prompt(r"""
            const feedData = {
              v: 2,
              providers: {
                alpha: { id: "alpha", name: "Alpha", noun: "alpha", caps: ["prompts"] },
                beta: { id: "beta", name: "Beta", noun: "beta", caps: [] },
              },
              terms: {
                t9: { provider: "alpha", turns: [
                  { text: "one", ts: "2026-11-17T01:00:00Z" },
                  { text: "two", full: "two\nmore", ts: "2026-11-17T02:00:00Z" },
                ] },
                t10: { provider: "beta", turns: [{ text: "should hide" }] },
              },
            };
            const prov = makeProvider({ feed: () => feedData });
            const s9 = prov.session("t9");
            const s10 = prov.session("t10");
            const read = (addr) => {
              const sess = prov.session(addr);
              return sess && prov.of(sess)?.can("prompts") ? P.latestPrompt(sess) : null;
            };
            return {
              t9HasTurns: Object.hasOwn(s9, "turns"),
              t9Prompts: s9.prompts,
              t10Prompts: s10.prompts,
              t9: read("t9"),
              t10: read("t10"),
              missing: read("t404"),
            };
        """)
        self.assertFalse(r["t9HasTurns"])
        self.assertEqual(len(r["t9Prompts"]), 2)
        self.assertEqual(r["t10Prompts"], [])
        self.assertEqual(r["t9"]["text"], "two")
        self.assertEqual(r["t9"]["count"], 2)
        self.assertEqual([x["text"] for x in r["t9"]["history"]], ["two", "one"])
        self.assertIsNone(r["t10"])
        self.assertIsNone(r["missing"])


@unittest.skipUnless(NODE, "node is not installed")
class EffectiveStatusHeader(unittest.TestCase):
    """Pane header status mark, tooltip, crumb menu, and state command use effectiveStatus()."""

    def _run_header(self, scenario):
        with tempfile.TemporaryDirectory(prefix="ob-pane-eff-") as tmp:
            p = Path(tmp)
            kit_dir = Path(ROOT, "kit")
            for f in kit_dir.glob("*.js"):
                txt = f.read_text(encoding="utf-8")
                if f.name == "kit.js":
                    txt = local_imports(txt)
                (p / f.name).write_text(txt, encoding="utf-8")
            for name in ("main.js", "follow.js", "detach.js", "prompt.js"):
                txt = Path(ROOT, "mods", "ob-pane", name).read_text(encoding="utf-8")
                if name in ("main.js", "follow.js"):
                    txt = local_imports(txt)
                (p / name).write_text(txt, encoding="utf-8")
            (p / "gpui-kit.js").write_text(
                "export class View {}\n"
                "export function mk(tag, extra = {}) {\n"
                "  const rec = { tag, id: null, tooltip: null, children: [], ...extra };\n"
                "  const pr = new Proxy(() => pr, {\n"
                "    get(_t, prop) {\n"
                "      if (prop === '__rec') return rec;\n"
                "      if (prop === 'id') return (v) => { rec.id = v; return pr; };\n"
                "      if (prop === 'tooltip') return (v) => { rec.tooltip = v; return pr; };\n"
                "      if (prop === 'child') return (c) => { rec.children.push(c?.__rec ?? c); return pr; };\n"
                "      if (prop === 'children') return (cs) => { for (const c of cs ?? []) rec.children.push(c?.__rec ?? c); return pr; };\n"
                "      if (prop === 'when') return (c, fn) => { if (c) fn(pr); return pr; };\n"
                "      return () => pr;\n"
                "    },\n"
                "  });\n"
                "  return pr;\n"
                "}\n"
                "export const div = () => mk('div');\n"
                "export const svg = (path) => mk('svg', { path });\n"
                "export const image = (path) => mk('image', { path });\n",
                encoding="utf-8",
            )
            (p / "gpui-base.js").write_text(
                "import { mk } from './gpui-kit.js';\n"
                "export const h_flex = () => mk('h_flex');\n"
                "export const v_flex = () => mk('v_flex');\n"
                "export const ScrollHandle = { new: () => ({}) };\n"
                "export const Scrollbar = { vertical: () => mk('scrollbar') };\n",
                encoding="utf-8",
            )
            (p / "herdr.js").write_text(
                "const S = globalThis.__SCENARIO__;\n"
                "export const menus = [];\n"
                "export const theme = () => ({ working: '#0f0', blocked: '#f00', done: '#0af', idle: '#888', dim: '#666', ansi2: '#0a0', foreground: '#fff', muted: '#aaa', background: '#111', chrome: '#111', border: '#222', hover: '#222', raised: '#181818', accent: '#44f', input: '#333' });\n"
                "export const run = () => {};\n"
                "export const exec = async () => ({ code: 0, stdout: '' });\n"
                "export const openOverlay = (o) => { menus.push(o); };\n"
                "export const closeOverlay = () => {};\n"
                "export const layout = () => ({});\n"
                "export const shared = (k) => (k ? (S.shared ?? {})[k] : (S.shared ?? {}));\n"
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
                "export const props = () => S.props ?? {};\n"
                "export const nextCommand = () => new Promise(() => {});\n"
                "export const settings = () => ({ zoom: 1 });\n"
                "export const notify = () => {};\n",
                encoding="utf-8",
            )
            code = (
                "globalThis.localStorage = { getItem: () => null, setItem: () => {} };\n"
                f"globalThis.__SCENARIO__ = {json.dumps(scenario)};\n"
                f"const {{ default: PaneHeader }} = await import({json.dumps((p / 'main.js').as_uri())});\n"
                f"const {{ menus }} = await import({json.dumps((p / 'herdr.js').as_uri())});\n"
                "const logs = [];\n"
                "const origLog = console.log;\n"
                "console.log = (...a) => logs.push(a.join(' '));\n"
                "const view = new PaneHeader();\n"
                "const cx = { focus_handle: () => ({ focus() {} }), timer: { after() {} }, spawn() {}, notify() {} };\n"
                "view.init({}, cx);\n"
                "const tree = view.header(cx, false).__rec;\n"
                "view.command('state');\n"
                "view.command(`crumb:${globalThis.__SCENARIO__.props.pane}@tab`);\n"
                "console.log = origLog;\n"
                "const svgs = [], tips = [], texts = [];\n"
                "const walk = (n) => {\n"
                "  if (typeof n === 'string') { texts.push(n); return; }\n"
                "  if (!n || typeof n !== 'object') return;\n"
                "  if (n.tag === 'svg' && n.path) svgs.push(n.path);\n"
                "  if (n.tooltip) tips.push(n.tooltip);\n"
                "  for (const c of n.children ?? []) walk(c);\n"
                "};\n"
                "walk(tree);\n"
                "const stateLine = logs.find((l) => l.startsWith('ob-pane: state '));\n"
                "const state = stateLine ? JSON.parse(stateLine.slice('ob-pane: state '.length)) : null;\n"
                "const tabMenu = menus[0]?.props?.items ?? [];\n"
                "console.log(JSON.stringify({ svgs, tips, texts, state, tabMenu }));\n"
            )
            return run_module(code)

    def test_scheduled_idle_pane_renders_working_spinner_and_blocked_stays_blocked(self):
        base_shared = {
            "ob.subagents": {
                "v": 2,
                "providers": {"alpha": {"id": "alpha", "name": "Alpha", "noun": "Alpha agent", "caps": ["title"]}},
                "terms": {
                    "t_cron": {"provider": "alpha", "scheduled": 1},
                    "t_blk": {"provider": "alpha", "scheduled": 1},
                    "t_fail": {"provider": "alpha", "scheduled": 1},
                },
                "runs": [],
                "subagents": [],
            },
        }
        spaces = [{"id": "sp1", "name": "work", "tabs": [{"id": "tb1", "name": "tab1"}]}]
        panes = [
            {"pane": "p_cron", "tab": "tb1", "terminal": "t_cron", "status": "idle", "focused": True},
            {"pane": "p_blk", "tab": "tb1", "terminal": "t_blk", "status": "blocked"},
            {"pane": "p_fail", "tab": "tb1", "terminal": "t_fail", "status": "failed"},
        ]
        terms = [
            {"address": "t_cron", "state": "live", "status": "idle"},
            {"address": "t_blk", "state": "live", "status": "blocked"},
            {"address": "t_fail", "state": "live", "status": "failed"},
        ]
        r_cron = self._run_header({"props": {"pane": "p_cron"}, "spaces": spaces, "panes": panes, "terminals": terms, "shared": base_shared})
        self.assertTrue(any(s.endswith("/spinner.svg") for s in r_cron["svgs"]), r_cron["svgs"])
        self.assertIn("working", r_cron["tips"])
        self.assertEqual(r_cron["state"]["status"], "working")
        cron_menu = next(it for it in r_cron["tabMenu"] if it.get("args", {}).get("pane") == "p_cron")
        self.assertEqual(cron_menu.get("hint"), "working")

        r_blk = self._run_header({"props": {"pane": "p_blk"}, "spaces": spaces, "panes": panes, "terminals": terms, "shared": base_shared})
        self.assertIn("Needs you", r_blk["texts"])
        self.assertEqual(r_blk["state"]["status"], "blocked")

        r_fail = self._run_header({"props": {"pane": "p_fail"}, "spaces": spaces, "panes": panes, "terminals": terms, "shared": base_shared})
        self.assertTrue(any(s.endswith("/circle-x.svg") for s in r_fail["svgs"]), r_fail["svgs"])
        self.assertIn("failed", r_fail["tips"])
        self.assertEqual(r_fail["state"]["status"], "failed")


if __name__ == "__main__":
    unittest.main()
