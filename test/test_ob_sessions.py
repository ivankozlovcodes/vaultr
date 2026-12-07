"""mods/ob-sessions (the Sessions tree) names panes for what they run, through the kit's one rule (paneLabelOf). A tab
keeps its own name. A tab that holds exactly one pane and shows as that pane's row shows the pane's label under its
name when the two differ. The tree is built from live Herdr lists, so these are wiring checks on the source."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from node_stub import KIT_HELPERS_JS, local_imports

ROOT = home_guard.ROOT
MAIN = Path(ROOT, "mods", "ob-sessions", "main.js")


class PaneNames(unittest.TestCase):
    def setUp(self):
        self.src = MAIN.read_text(encoding="utf-8")

    def test_a_pane_row_is_named_by_the_kit_rule_with_its_tab_name_passed_in(self):
        self.assertIn('paneLabelOf(p, tabShown && tab?.named ? tabLabel(tab, ps) : "")', self.src)

    def test_the_old_pane_name_is_no_longer_used_for_rows(self):
        self.assertNotIn("paneName(p)", self.src)

    def test_a_tab_row_still_shows_the_tab_name(self):
        self.assertRegex(self.src, r'kind: "tab", label, text: label')

    def test_a_single_pane_tab_row_gets_the_pane_label_as_secondary_text_when_it_differs(self):
        self.assertIn('paneSecondary(label, paneLabelOf(mine[0], tab.named ? label : ""))', self.src)

    def test_the_secondary_text_is_drawn_in_the_tab_row(self):
        self.assertRegex(self.src, r"n\.secondary[\s\S]{0,200}text_color\(t\.dim\)")


class MacKeys(unittest.TestCase):
    def test_cmd_enter_opens_to_the_right_like_ctrl_enter(self):
        # On macOS install.sh binds cmd-enter where keys/ says ctrl-enter; the tree's own key handler takes both.
        src = MAIN.read_text(encoding="utf-8")
        self.assertRegex(src, r'case "ctrl-enter": case "cmd-enter": if \(this\.once\("open-right"\)\)')

    def test_cmd_backspace_closes_selected_row_like_delete(self):
        src = MAIN.read_text(encoding="utf-8")
        self.assertRegex(src, r'case "delete": case "cmd-backspace": if \(this\.once\("close"\)\)')


MATCH = Path(ROOT, "mods", "ob-sessions", "match.js")
NODE = shutil.which("node")


def match_q(q, text):
    src = (f'import {{ matchQ }} from "{MATCH.as_uri()}";\n'
           f'console.log(JSON.stringify(matchQ({json.dumps(q)}, {json.dumps(text)})));')
    out = subprocess.run([NODE, "--input-type=module", "-e", src], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise AssertionError(out.stderr.strip() or "node failed")
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class Filter(unittest.TestCase):
    """The tree's filter: the kit's fuzzy() (every space-separated term, anywhere, in any order), but a term's own
    letters may not spread over the whole label. The spread is checked per term, not from the first term's hit to
    the last one's."""

    def test_two_terms_far_apart_match(self):
        self.assertIsNotNone(match_q("vault test", "vaultr · ~/src/projects/foo/test"))
        self.assertIsNotNone(match_q("test vault", "vaultr · ~/src/projects/foo/test"))

    def test_a_single_term_still_may_not_spread(self):
        # fuzzy() lets a short term's letters spread inside one long word; the filter does not.
        self.assertIsNone(match_q("vrst", "v" + "a" * 20 + "rst"))
        self.assertIsNotNone(match_q("vrst", "vxrst"))
        self.assertIsNone(match_q("vault vrst", "vault " + "v" + "a" * 20 + "rst"))

    def test_a_missing_term_fails(self):
        self.assertIsNone(match_q("vault zebra", "vaultr · ~/src/projects/foo/test"))

    def test_empty_query_matches_with_no_hits(self):
        self.assertEqual(match_q("", "anything"), {"score": 0, "hits": []})

    def test_main_uses_the_module(self):
        src = MAIN.read_text(encoding="utf-8")
        self.assertIn('import { matchQ } from "./match.js";', src)
        self.assertNotIn("function matchQ(", src)


HIDDEN_JS = Path(ROOT, "kit", "hidden.js")


def hidden_eval(expr, payload=None):
    src = (f'import * as H from "{HIDDEN_JS.as_uri()}";\n'
           f'const d = {json.dumps(payload)};\n'
           f'console.log(JSON.stringify({expr}));')
    out = subprocess.run([NODE, "--input-type=module", "-e", src], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise AssertionError(out.stderr.strip() or "node failed")
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class HiddenRules(unittest.TestCase):
    """Pure hidden rules in kit/hidden.js: machine keys, normalization, inheritance, and patch."""

    def test_m_key_of_normalizes_local_and_remotes(self):
        got = hidden_eval("[H.mKeyOf(null), H.mKeyOf(undefined), H.mKeyOf(''), H.mKeyOf('devbox')]")
        self.assertEqual(got, ["local", "local", "local", "devbox"])

    def test_norm_hidden_creates_sets(self):
        raw = {"machines": ["local"], "spaces": ["s1"], "tabs": ["t1"]}
        got = hidden_eval("(() => { const h = H.normHidden(d); return { m: [...h.machines], s: [...h.spaces], t: [...h.tabs] }; })()", raw)
        self.assertEqual(got, {"m": ["local"], "s": ["s1"], "t": ["t1"]})

    def test_is_machine_hidden_for_local_and_remote(self):
        raw = {"machines": ["local", "box1"], "spaces": [], "tabs": []}
        got = hidden_eval("(() => { const h = H.normHidden(d); return [H.isMachineHidden(h, null), H.isMachineHidden(h, ''), H.isMachineHidden(h, 'box1'), H.isMachineHidden(h, 'box2')]; })()", raw)
        self.assertEqual(got, [True, True, True, False])

    def test_is_space_hidden_inherits_from_machine(self):
        raw = {"machines": ["local"], "spaces": ["s-remote"], "tabs": []}
        got = hidden_eval("""(() => {
            const h = H.normHidden(d);
            return [
                H.isSpaceHidden(h, { id: 's-local', machine: null }),
                H.isSpaceHidden(h, { id: 's-remote', machine: 'devbox' }),
                H.isSpaceHidden(h, { id: 's-visible', machine: 'devbox' }),
            ];
        })()""", raw)
        self.assertEqual(got, [True, True, False])

    def test_is_tab_hidden_inherits_from_space_and_machine_and_settled(self):
        raw = {"machines": ["local"], "spaces": ["s-hidden"], "tabs": ["t-hidden"]}
        got = hidden_eval("""(() => {
            const h = H.normHidden(d);
            const spLocal = { id: 's1', machine: null };
            const spHidden = { id: 's-hidden', machine: 'devbox' };
            const spVisible = { id: 's-vis', machine: 'devbox' };
            return [
                H.isTabHidden(h, { id: 't1' }, spLocal),
                H.isTabHidden(h, { id: 't2' }, spHidden),
                H.isTabHidden(h, { id: 't-hidden' }, spVisible),
                H.isTabHidden(h, { id: 't-settled', settled: true }, spVisible),
                H.isTabHidden(h, { id: 't-normal' }, spVisible),
            ];
        })()""", raw)
        self.assertEqual(got, [True, True, True, True, False])

    def test_patch_hidden_toggles_entries(self):
        raw = {"machines": ["box1"], "spaces": [], "tabs": []}
        got = hidden_eval("""(() => {
            let cur = H.patchHidden(d, 'machine', 'local', true);
            cur = H.patchHidden(cur, 'space', 'sp1', true);
            cur = H.patchHidden(cur, 'tab', 'tb1', true);
            cur = H.patchHidden(cur, 'machine', 'box1', false);
            return cur;
        })()""", raw)
        self.assertEqual(set(got["machines"]), {"local"})
        self.assertEqual(set(got["spaces"]), {"sp1"})
        self.assertEqual(set(got["tabs"]), {"tb1"})


class SessionsHideWiring(unittest.TestCase):
    def setUp(self):
        self.src = MAIN.read_text(encoding="utf-8")
        self.agents_src = Path(ROOT, "mods", "ob-agents", "main.js").read_text(encoding="utf-8")
        self.tabs_src = Path(ROOT, "mods", "ob-tabs", "main.js").read_text(encoding="utf-8")
        self.switcher_src = Path(ROOT, "mods", "ob-switcher", "main.js").read_text(encoding="utf-8")

    def test_settle_wording_is_retired_in_sessions_menu(self):
        self.assertNotIn('"Settle"', self.src)
        self.assertNotIn('"Unsettle"', self.src)
        self.assertIn('"Hide space"', self.src)
        self.assertIn('"Hide machine"', self.src)
        self.assertIn('"Hide tab"', self.src)
        self.assertIn('"Show tab"', self.src)

    def test_hidden_drawer_replaces_old_shelf(self):
        self.assertIn('"row-hidden-hdr"', self.src)
        self.assertIn('Hidden (${r.count})', self.src)
        self.assertNotIn('"row-shelf"', self.src)

    def test_agents_panel_preserves_blocked_agents_when_hidden(self):
        self.assertIn('normStatus(a.status) === "blocked"', self.agents_src)
        self.assertIn("isMachineHidden", self.agents_src)
        self.assertIn("isSpaceHidden", self.agents_src)
        self.assertIn("isTabHidden", self.agents_src)

    def test_tabs_bar_filters_hidden_tabs_unless_active(self):
        self.assertIn('!isTabHidden(h, x, space) || x.active', self.tabs_src)

    def test_quick_switcher_auto_unhides_selected_hidden_items(self):
        self.assertIn('updateHidden', self.switcher_src)
        self.assertIn('patchHidden', self.switcher_src)

    def test_node_row_and_space_node_variables_defined(self):
        # Regression test for runtime crash: label was undefined in spaceNode, hovered and isSub undefined in nodeRow
        space_node = re.search(r'const spaceNode = \([\s\S]*?\n    \};', self.src)
        self.assertIsNotNone(space_node)
        self.assertNotIn("paneSecondary(label", space_node.group(0))

        node_row = re.search(r'nodeRow\(r, t, sel, now\) \{[\s\S]*?\n  \}', self.src)
        self.assertIsNotNone(node_row)
        self.assertIn("const isSub = SUB_KINDS.has(n.kind);", node_row.group(0))
        self.assertIn("const hovered = this.hover === r.key || cur;", node_row.group(0))

    def test_sessions_migrates_legacy_hidden_without_ls_mirror(self):
        # ob-sessions keeps only the one-time machines.hidden and settled-tab migration into shared("ob.hidden"),
        # while kit.js keeps plain unprefixed localStorage JSON helpers (lsGet/lsSet) for panel view settings:
        # the panel uses them for its own view state, and never for the shared hidden or dismissed sets.
        self.assertNotRegex(self.src, r'ls(Get|Set)\("(hidden|dismissed)"')
        self.assertNotIn('lsSet("machines.hidden"', self.src)
        self.assertNotIn("localStorage", self.src)
        kit_src = Path(ROOT, "kit", "kit.js").read_text(encoding="utf-8")
        self.assertNotIn("lsKey", kit_src)
        self.assertIn("export function lsGet(", kit_src)
        self.assertIn("export function lsSet(", kit_src)
        self.assertIn("localStorage.getItem(k)", kit_src)
        self.assertIn("localStorage.setItem(k, JSON.stringify(v))", kit_src)


@unittest.skipUnless(NODE, "node is not installed")
class WorktreeModGate(unittest.TestCase):
    def test_hasMod_checks_mod_json_or_main_js_under_appHome(self):
        with tempfile.TemporaryDirectory(prefix="kit-hasmod-") as folder:
            for path in glob.glob(os.path.join(ROOT, "kit", "*.js")):
                shutil.copy(path, os.path.join(folder, os.path.basename(path)))
            kit_src = Path(folder, "kit.js").read_text(encoding="utf-8")
            kit_src = local_imports(kit_src)
            Path(folder, "kit.js").write_text(kit_src, encoding="utf-8")
            Path(folder, "gpui-kit.js").write_text("export const div = () => null; export const svg = () => null; export const image = () => null;\n", encoding="utf-8")
            Path(folder, "gpui-base.js").write_text("export const h_flex = () => null; export const v_flex = () => null;\n", encoding="utf-8")
            herdr_fns = ["theme", "run", "exec", "openOverlay", "closeOverlay", "layout", "shared", "setShared", "keys", "spaces", "agents", "terminals", "panes", "focused", "home", "window"]
            Path(folder, "herdr.js").write_text(
                "".join(f"export const {n} = () => [];\n" for n in herdr_fns)
                + 'const FILES = new Map([\n'
                + '  ["/app/mods/worktree/mod.json", "{}"],\n'
                + '  ["/app/mods/only-main/main.js", "export default class {}"],\n'
                + ']);\n'
                + 'export const appHome = () => "/app";\n'
                + 'export const readTextFile = async (p) => {\n'
                + '  if (p.includes("/boom/")) throw new Error("read fail");\n'
                + '  return FILES.get(p) ?? null;\n'
                + '};\n',
                encoding="utf-8",
            )
            code = (
                f'import {{ hasMod }} from "{Path(folder, "kit.js").as_uri()}";\n'
                'const out = await Promise.all(['
                'hasMod("worktree"), hasMod("only-main"), hasMod("missing"), hasMod("boom")'
                ']);\n'
                'console.log(JSON.stringify(out));'
            )
            res = subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(json.loads(res.stdout), [True, True, False, False])

    def test_sessions_probes_worktree_mod_and_gates_worktree_menu_items(self):
        src = MAIN.read_text(encoding="utf-8")
        self.assertIn('hasMod', src.split('from "./kit.js"')[0])
        self.assertIn('this.hasWorktreeMod = false;', src)
        self.assertIn('hasMod("worktree")', src)
        self.assertIn('if (g && this.hasWorktreeMod)', src)
        block = src[src.index('if (g && this.hasWorktreeMod)'):src.index('items.push({ label: "Move up"', src.index('if (g && this.hasWorktreeMod)'))]
        self.assertIn('New worktree…', block)
        self.assertIn('Open worktree…', block)
        self.assertIn('Remove worktree…', block)



@unittest.skipUnless(NODE, "node is not installed")
class SessionsDragPaths(unittest.TestCase):
    """Native drag_paths on space rows (s.folder) and pane rows (p.cwd), preserving clicks, right-clicks, and tab reorder."""

    def _run_sessions(self, script_body):
        with tempfile.TemporaryDirectory(prefix="ob-sessions-drag-") as folder:
            mod_dir = Path(folder)
            src = MAIN.read_text(encoding="utf-8")
            src = local_imports(src)
            (mod_dir / "main.js").write_text(src, encoding="utf-8")
            shutil.copy(MATCH, mod_dir / "match.js")
            shutil.copy(Path(ROOT, "kit", "fuzzy.js"), mod_dir / "fuzzy.js")
            (mod_dir / "git.js").write_text(
                "export class Git { due() { return new Set(); } of() { return null; } refresh() {} }\n",
                encoding="utf-8",
            )
            (mod_dir / "package.json").write_text('{"type":"module"}\n', encoding="utf-8")
            (mod_dir / "gpui-kit.js").write_text(
                "export class View {}\n"
                "export const elements = new Map();\n"
                "export function makeEl() {\n"
                "  const rec = { id: null, drag: null, down: {}, up: {}, move: [], hover: [], click: [] };\n"
                "  const p = new Proxy(() => p, {\n"
                "    get(_t, prop) {\n"
                "      if (prop === '__rec') return rec;\n"
                "      if (prop === 'id') return (v) => { rec.id = v; elements.set(v, rec); return p; };\n"
                "      if (prop === 'when') return (c, fn) => { if (c) fn(p); return p; };\n"
                "      if (prop === 'drag_paths') return (paths, opts) => { rec.drag = { paths, opts }; return p; };\n"
                "      if (prop === 'on_mouse_down') return (btn, fn) => { (rec.down[btn] ??= []).push(fn); return p; };\n"
                "      if (prop === 'on_mouse_up') return (btn, fn) => { (rec.up[btn] ??= []).push(fn); return p; };\n"
                "      if (prop === 'on_mouse_move') return (fn) => { rec.move.push(fn); return p; };\n"
                "      if (prop === 'on_hover') return (fn) => { rec.hover.push(fn); return p; };\n"
                "      if (prop === 'on_click') return (fn) => { rec.click.push(fn); return p; };\n"
                "      return () => p;\n"
                "    },\n"
                "  });\n"
                "  return p;\n"
                "}\n"
                "export const div = () => makeEl();\n",
                encoding="utf-8",
            )
            (mod_dir / "gpui-base.js").write_text(
                'import { makeEl } from "./gpui-kit.js";\n'
                "export const h_flex = () => makeEl(), v_flex = () => makeEl();\n"
                "export const Input = { new: () => makeEl() };\n"
                "export const InputState = { new: () => ({ on() {}, value: () => '', set_value() {}, focus() {} }) };\n"
                "export const ScrollHandle = { new: () => ({ scroll_to_item() {} }) };\n"
                "export const Scrollbar = { vertical: () => makeEl() };\n",
                encoding="utf-8",
            )
            (mod_dir / "herdr.js").write_text(
                "export const state = { spaces: [], machines: [], panes: [], terminals: [], focused: null, agents: [], runs: [], menus: [], shared: {}, notifies: [], copied: [], buttons: new Map() };\n"
                "export const spaces = () => state.spaces;\n"
                "export const machines = () => state.machines;\n"
                "export const panes = () => state.panes;\n"
                "export const terminals = () => state.terminals;\n"
                "export const focused = () => state.focused;\n"
                "export const agents = () => state.agents;\n"
                "export const run = (cmd, args) => state.runs.push([cmd, args]);\n"
                "export const notify = (o) => state.notifies.push(o);\n"
                "export const hc = async () => ({ code: 1, stdout: '', stderr: '' });\n"
                "export const theme = () => ({ chrome: '#111', hover: '#222', selected: '#333', accent: '#444', foreground: '#fff', muted: '#aaa', dim: '#777', border: '#222', raised: '#181818', ansi2: '#0f0', ansi1: '#f00', ansi5: '#a0f', blocked: '#f80' });\n"
                "export const shared = (k) => state.shared[k];\n"
                "export const setShared = (k, v) => { state.shared[k] = v; };\n"
                "export const props = () => ({ slot: 'ob-sessions' });\n"
                "export const nextCommand = () => new Promise(() => {});\n"
                "export const settings = () => ({ zoom: 1 });\n"
                "export const window = () => ({ active: true, platform: 'linux' });\n",
                encoding="utf-8",
            )
            (mod_dir / "kit.js").write_text(
                'import { makeEl } from "./gpui-kit.js";\n'
                'import { state } from "./herdr.js";\n'
                "export const S = { pad: 8, toolbar: 32, row: 26, rowSm: 22, iconSm: 14, iconXs: 12, text: 13, textSm: 12, textXs: 11, radius: 4 };\n"
                "export const RANK = { blocked: 5, done: 3, working: 2, idle: 1 };\n"
                "export const alpha = () => '#000';\n"
                "export const icon = () => makeEl();\n"
                "export const programIcon = () => makeEl();\n"
                "export const normStatus = (s) => s ?? null;\n"
                "export const statusMark = () => makeEl();\n"
                "export const needsYou = () => makeEl();\n"
                "export const iconButton = (o) => { if (o?.id) state.buttons.set(o.id, o); return makeEl().id(o?.id ?? null); };\n"
                "export const copyText = (_cx, txt) => state.copied.push(txt);\n"
                "export const badge = () => makeEl();\n"
                "export const treeRow = (o) => {\n"
                "  const el = makeEl().id(o.id);\n"
                "  if (o.onRight) el.on_mouse_down('right', (e, cx) => o.onRight(e, cx));\n"
                "  return el;\n"
                "};\n"
                "export const avatar = () => makeEl();\n"
                "export const emptyState = () => makeEl();\n"
                "export const inputFrame = () => makeEl();\n"
                "export const openMenu = (items, opts) => state.menus.push({ items, opts });\n"
                "export const ago = () => '1m';\n"
                "export const dur = () => '1s';\n"
                "export const tilde = (p) => p ?? '';\n"
                "export const highlight = () => makeEl();\n"
                "export const takeFocus = () => {};\n"
                "export const bindingFor = () => null;\n"
                "export const chordLabel = (k) => k;\n"
                "export const isBookmarked = () => false;\n"
                "export const toggleBookmark = () => {};\n"
                "export const machineLabel = (m) => m ?? 'This computer';\n"
                "export const machineOf = (addr) => (String(addr ?? '').includes('/') ? String(addr).split('/')[0] : null);\n"
                "export const tabLabel = (t) => t?.name ?? 'tab';\n"
                "export const paneLabelOf = (p) => p?.title || p?.pane || 'pane';\n"
                "export const paneSecondary = () => null;\n"
                "export const place = (s, ps = []) => { const tabs = new Set((s?.tabs ?? []).map((c) => c.id)); return ps.find((p) => tabs.has(p.tab) && p.cwd)?.cwd || s?.folder || ''; };\n"
                "export const openView = () => {};\n"
                "export const mKeyOf = (m) => m || 'local';\n"
                "export const normHidden = () => ({ machines: new Set(), spaces: new Set(), tabs: new Set() });\n"
                "export const isMachineHidden = () => false;\n"
                "export const isSpaceHidden = () => false;\n"
                "export const isTabHidden = () => false;\n"
                "export const patchHidden = (c) => c;\n"
                "export const getHidden = () => ({ machines: [], spaces: [], tabs: [] });\n"
                "export const updateHidden = () => {};\n"
                "export const hasMod = async () => false;\n"
                "export const paneAttention = () => null;\n"
                "export const tabAttention = () => null;\n"
                "export const spaceAttention = () => null;\n"
                "export const getDismissed = () => ({});\n"
                "export const terminalsByAddress = () => new Map();\n"
                + KIT_HELPERS_JS,
                encoding="utf-8",
            )
            code = (
                f'import Sessions, {{ dragSpec }} from "{(mod_dir / "main.js").as_uri()}";\n'
                f'import {{ elements }} from "{(mod_dir / "gpui-kit.js").as_uri()}";\n'
                f'import {{ state }} from "{(mod_dir / "herdr.js").as_uri()}";\n'
                "globalThis.localStorage = { getItem: () => null, setItem() {} };\n"
                "const cx = { focus_handle: () => ({ focus() {} }), spawn: () => {}, timer: { every: () => {}, after: () => {} }, notify: () => {}, stop_propagation: () => {} };\n"
                + script_body
            )
            res = subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            return json.loads(res.stdout)

    def test_dragSpec_handles_space_pane_remote_local_and_non_absolute(self):
        got = self._run_sessions("""
            console.log(JSON.stringify({
              localSpace: dragSpec({ kind: 'space', space: { id: 's1', folder: '/srv/repo', machine: null }, reps: { terminal: 't1' } }),
              remoteSpace: dragSpec({ kind: 'space', space: { id: 's2', folder: '/srv/repo', machine: 'devbox' }, reps: {} }),
              relSpace: dragSpec({ kind: 'space', space: { id: 's3', folder: '~/repo', machine: null }, reps: {} }),
              remotePaneByAddr: dragSpec({ kind: 'pane', space: { id: 's1', machine: null }, pane: { pane: 'p1', cwd: '/srv/pkg', terminal: 'devbox/t9' }, reps: {} }),
              remotePaneBySpace: dragSpec({ kind: 'pane', space: { id: 's2', machine: 'devbox' }, pane: { pane: 'p2', cwd: '/srv/pkg', terminal: 't9' }, reps: {} }),
              localPane: dragSpec({ kind: 'pane', space: { id: 's1', machine: null }, pane: { pane: 'p3', cwd: '/srv/local', terminal: 't3' }, reps: {} }),
              badPane: dragSpec({ kind: 'pane', space: { id: 's1', machine: null }, pane: { pane: 'p4', cwd: '/srv/bad\\npath', terminal: 't4' }, reps: {} }),
              tabNode: dragSpec({ kind: 'tab', space: { id: 's1', folder: '/srv/repo' }, tab: { id: 'tb1' }, reps: {} }),
            }));
        """)
        self.assertEqual(got["localSpace"], {"paths": ["/srv/repo"], "on": None})
        self.assertEqual(got["remoteSpace"], {"paths": ["/srv/repo"], "on": "devbox"})
        self.assertIsNone(got["relSpace"])
        self.assertEqual(got["remotePaneByAddr"], {"paths": ["/srv/pkg"], "on": "devbox"})
        self.assertEqual(got["remotePaneBySpace"], {"paths": ["/srv/pkg"], "on": "devbox"})
        self.assertEqual(got["localPane"], {"paths": ["/srv/local"], "on": None})
        self.assertIsNone(got["badPane"])
        self.assertIsNone(got["tabNode"])

    def test_render_wires_drag_paths_and_preserves_click_right_click_and_tab_reorder(self):
        got = self._run_sessions("""
            state.spaces = [
              { id: 'sp1', name: 'Repo', folder: '/srv/repo', machine: 'devbox', active: true, tabs: [
                { id: 'tb1', name: 'One', active: true, index: 0 },
                { id: 'tb2', name: 'Two', active: false, index: 1 },
              ] },
            ];
            state.panes = [
              { pane: 'p1', tab: 'tb1', cwd: '/srv/repo/src', terminal: 'devbox/t1', title: 'sh' },
              { pane: 'p2', tab: 'tb1', cwd: 'relative', terminal: 'devbox/t2', title: 'sh2' },
              { pane: 'p3', tab: 'tb2', cwd: '/srv/repo/doc', terminal: 'devbox/t3', title: 'doc' },
            ];
            const view = new Sessions();
            view.init({}, cx);
            view.render(cx);
            const dragMap = {
              space: elements.get('row-s:sp1')?.drag ?? null,
              tab1: elements.get('row-t:tb1')?.drag ?? null,
              tab2: elements.get('row-t:tb2')?.drag ?? null,
              pane1: elements.get('row-p:p1')?.drag ?? null,
              pane2: elements.get('row-p:p2')?.drag ?? null,
            };
            // Click pane1 -> space.select + tab.select + pane.focus.
            for (const fn of elements.get('row-p:p1').down.left) fn({ click_count: 1 }, cx);
            for (const fn of elements.get('row-p:p1').up.left) fn({ click_count: 1 }, cx);
            const afterClick = [...state.runs];
            state.runs.length = 0;
            // Right-click space -> opens menu.
            for (const fn of elements.get('row-s:sp1').down.right) fn({}, cx);
            const menuCount = state.menus.length;
            // Drag tab1 onto tab2 -> tab.move.
            for (const fn of elements.get('row-t:tb1').down.left) fn({ click_count: 1 }, cx);
            for (const fn of elements.get('row-t:tb2').move) fn({}, cx);
            for (const fn of elements.get('row-t:tb2').up.left) fn({ click_count: 1 }, cx);
            const afterReorder = [...state.runs];
            console.log(JSON.stringify({ dragMap, afterClick, menuCount, afterReorder }));
        """)
        self.assertEqual(got["dragMap"]["space"], {"paths": ["/srv/repo"], "opts": {"on": "devbox"}})
        self.assertIsNone(got["dragMap"]["tab1"])
        self.assertIsNone(got["dragMap"]["tab2"])
        self.assertEqual(got["dragMap"]["pane1"], {"paths": ["/srv/repo/src"], "opts": {"on": "devbox"}})
        self.assertIsNone(got["dragMap"]["pane2"])
        self.assertEqual(got["afterClick"][-1], ["pane.focus", {"pane": "p1"}])
        self.assertEqual(got["menuCount"], 1)
        self.assertEqual(got["afterReorder"], [["tab.move", {"id": "tb1", "index": 2}]])

    def test_copy_path_command_hotkey_menu_kbd_and_hover_buttons(self):
        got = self._run_sessions("""
            state.spaces = [
              { id: 'sp1', name: 'Repo', folder: '/srv/repo', machine: 'devbox', active: true, tabs: [
                { id: 'tb1', name: 'One', active: true, index: 0 },
                { id: 'tb2', name: 'Two', active: false, index: 1 },
              ] },
            ];
            state.panes = [
              { pane: 'p1', tab: 'tb1', cwd: '/srv/repo/src', terminal: 'devbox/t1', title: 'sh', focused: true },
              { pane: 'p2', tab: 'tb1', cwd: '/srv/repo/lib', terminal: 'devbox/t2', title: 'sh2', focused: false },
              { pane: 'p3', tab: 'tb2', cwd: '', terminal: 'devbox/t3', title: 'doc', focused: false },
            ];
            const view = new Sessions();
            view.init({}, cx);
            view.render(cx);

            // Command copy-path for space, tab (focused pane cwd), tab fallback (space folder), pane, and machine (warning).
            view.lastAct = {};
            view.command('copy-path:s:sp1', cx);
            view.lastAct = {};
            view.command('copy-path:t:tb1', cx);
            view.lastAct = {};
            view.command('copy-path:t:tb2', cx);
            view.lastAct = {};
            view.command('copy-path:p:p2', cx);
            view.lastAct = {};
            view.command('copy-path:m:devbox', cx);
            const copiedByCmd = [...state.copied];
            const warns = state.notifies.filter((n) => n.level === 'warning').map((n) => n.title);

            // Keyboard shortcut in Sessions tree (cmd-shift-c / ctrl-shift-c).
            state.copied.length = 0;
            view.cursor = 'p:p1';
            view.lastAct = {};
            view.key({ keystroke: 'cmd-shift-c' }, cx);
            view.cursor = 's:sp1';
            view.lastAct = {};
            view.key({ keystroke: 'ctrl-alt-c' }, cx);
            const copiedByKey = [...state.copied];

            // Row hover copy-path button on space, tab, and pane rows.
            state.copied.length = 0;
            const hoverBtns = {};
            for (const key of ['s:sp1', 't:tb1', 'p:p2']) {
              state.buttons.clear();
              view.hover = key;
              view.render(cx);
              const btn = state.buttons.get('copy-path-' + key);
              hoverBtns[key] = Boolean(btn);
              if (btn?.onClick) {
                view.lastAct = {};
                btn.onClick({}, cx);
              }
            }
            const copiedByBtn = [...state.copied];

            // Context menu Copy path items include kbd slot.
            const spaceMenu = view.menuItems(view.byKey.get('s:sp1'));
            const tabMenu = view.menuItems(view.byKey.get('t:tb1'));
            const paneMenu = view.menuItems(view.byKey.get('p:p1'));
            const menuCopyItems = [spaceMenu, tabMenu, paneMenu].map((m) => m.find((i) => i.label === 'Copy path')?.copy ?? null);
            console.log(JSON.stringify({ copiedByCmd, warns, copiedByKey, hoverBtns, copiedByBtn, menuCopyItems }));
        """)
        self.assertEqual(got["copiedByCmd"], ["/srv/repo/src", "/srv/repo/src", "/srv/repo/src", "/srv/repo/lib"])
        self.assertEqual(got["warns"], ["No path to copy"])
        self.assertEqual(got["copiedByKey"], ["/srv/repo/src", "/srv/repo/src"])
        self.assertEqual(got["hoverBtns"], {"s:sp1": True, "t:tb1": True, "p:p2": True})
        self.assertEqual(got["copiedByBtn"], ["/srv/repo/src", "/srv/repo/src", "/srv/repo/lib"])
        self.assertEqual(got["menuCopyItems"], ["/srv/repo/src", "/srv/repo/src", "/srv/repo/src"])


@unittest.skipUnless(NODE, "node is not installed")
class RenamedPanes(unittest.TestCase):
    """Pane rename actions (F2, double-click, command, context menu) and renamed-pane display/filtering/reveal."""

    def _run_sessions_real_names(self, script_body):
        with tempfile.TemporaryDirectory(prefix="ob-sessions-rename-") as folder:
            mod_dir = Path(folder)
            src = local_imports(MAIN.read_text(encoding="utf-8"))
            (mod_dir / "main.js").write_text(src, encoding="utf-8")
            shutil.copy(MATCH, mod_dir / "match.js")
            shutil.copy(Path(ROOT, "kit", "fuzzy.js"), mod_dir / "fuzzy.js")
            shutil.copy(Path(ROOT, "kit", "names.js"), mod_dir / "names.js")
            (mod_dir / "git.js").write_text(
                "export class Git { due() { return new Set(); } of() { return null; } refresh() {} }\n",
                encoding="utf-8",
            )
            (mod_dir / "package.json").write_text('{"type":"module"}\n', encoding="utf-8")
            (mod_dir / "gpui-kit.js").write_text(
                "export class View {}\n"
                "export const elements = new Map();\n"
                "export function makeEl() {\n"
                "  const rec = { id: null, down: {}, up: {}, move: [], hover: [], click: [] };\n"
                "  const p = new Proxy(() => p, {\n"
                "    get(_t, prop) {\n"
                "      if (prop === '__rec') return rec;\n"
                "      if (prop === 'id') return (v) => { rec.id = v; elements.set(v, rec); return p; };\n"
                "      if (prop === 'when') return (c, fn) => { if (c) fn(p); return p; };\n"
                "      if (prop === 'on_mouse_down') return (btn, fn) => { (rec.down[btn] ??= []).push(fn); return p; };\n"
                "      if (prop === 'on_mouse_up') return (btn, fn) => { (rec.up[btn] ??= []).push(fn); return p; };\n"
                "      if (prop === 'on_mouse_move') return (fn) => { rec.move.push(fn); return p; };\n"
                "      if (prop === 'on_hover') return (fn) => { rec.hover.push(fn); return p; };\n"
                "      if (prop === 'on_click') return (fn) => { rec.click.push(fn); return p; };\n"
                "      return () => p;\n"
                "    },\n"
                "  });\n"
                "  return p;\n"
                "}\n"
                "export const div = () => makeEl();\n",
                encoding="utf-8",
            )
            (mod_dir / "gpui-base.js").write_text(
                'import { makeEl } from "./gpui-kit.js";\n'
                "export const h_flex = () => makeEl(), v_flex = () => makeEl();\n"
                "export const Input = { new: () => makeEl() };\n"
                "export const InputState = { new: () => ({ on() {}, value: () => '', set_value() {}, focus() {} }) };\n"
                "export const ScrollHandle = { new: () => ({ scroll_to_item() {} }) };\n"
                "export const Scrollbar = { vertical: () => makeEl() };\n",
                encoding="utf-8",
            )
            (mod_dir / "herdr.js").write_text(
                "export const state = { spaces: [], machines: [], panes: [], terminals: [], focused: null, agents: [], runs: [], menus: [], shared: {}, notifies: [] };\n"
                "export const spaces = () => state.spaces;\n"
                "export const machines = () => state.machines;\n"
                "export const panes = () => state.panes;\n"
                "export const terminals = () => state.terminals;\n"
                "export const focused = () => state.focused;\n"
                "export const agents = () => state.agents;\n"
                "export const run = (cmd, args) => state.runs.push([cmd, args]);\n"
                "export const notify = (o) => state.notifies.push(o);\n"
                "export const hc = async () => ({ code: 1, stdout: '', stderr: '' });\n"
                "export const theme = () => ({ chrome: '#111', hover: '#222', selected: '#333', accent: '#444', foreground: '#fff', muted: '#aaa', dim: '#777', border: '#222', raised: '#181818', ansi2: '#0f0', ansi1: '#f00', ansi5: '#a0f', blocked: '#f80' });\n"
                "export const shared = (k) => state.shared[k];\n"
                "export const setShared = (k, v) => { state.shared[k] = v; };\n"
                "export const props = () => ({ slot: 'ob-sessions' });\n"
                "export const nextCommand = () => new Promise(() => {});\n"
                "export const settings = () => ({ zoom: 1 });\n"
                "export const window = () => ({ active: true, platform: 'linux' });\n",
                encoding="utf-8",
            )
            (mod_dir / "kit.js").write_text(
                'import { makeEl } from "./gpui-kit.js";\n'
                'import { state } from "./herdr.js";\n'
                'import { paneLabel, paneSecondary, tabDisplayName } from "./names.js";\n'
                'export { paneSecondary };\n'
                "export const S = { pad: 8, toolbar: 32, row: 26, rowSm: 22, iconSm: 14, iconXs: 12, text: 13, textSm: 12, textXs: 11, radius: 4 };\n"
                "export const RANK = { blocked: 5, done: 3, working: 2, idle: 1 };\n"
                "export const alpha = () => '#000';\n"
                "export const icon = () => makeEl();\n"
                "export const programIcon = () => makeEl();\n"
                "export const normStatus = (s) => s ?? null;\n"
                "export const statusMark = () => makeEl();\n"
                "export const needsYou = () => makeEl();\n"
                "export const iconButton = (o) => makeEl().id(o?.id ?? null);\n"
                "export const copyText = () => {};\n"
                "export const badge = () => makeEl();\n"
                "export const treeRow = (o) => makeEl().id(o.id);\n"
                "export const emptyState = () => makeEl();\n"
                "export const inputFrame = () => makeEl();\n"
                "export const openMenu = (items, opts) => state.menus.push({ items, opts });\n"
                "export const ago = () => '1m';\n"
                "export const dur = () => '1s';\n"
                "export const tilde = (p) => p ?? '';\n"
                "export const highlight = () => makeEl();\n"
                "export const takeFocus = () => {};\n"
                "export const bindingFor = () => null;\n"
                "export const chordLabel = (k) => k;\n"
                "export const isBookmarked = () => false;\n"
                "export const toggleBookmark = () => {};\n"
                "export const machineLabel = (m) => m ?? 'This computer';\n"
                "export const machineOf = (addr) => (String(addr ?? '').includes('/') ? String(addr).split('/')[0] : null);\n"
                "export const paneLabelOf = (p, tabName = '') => paneLabel(p, { folder: p?.cwd, home: '/fixture/user', tabName });\n"
                "export const tabLabel = (tab, ps) => {\n"
                "  const mine = (ps ?? []).filter((p) => p.tab === tab.id);\n"
                "  const lead = mine.find((p) => p.program?.agent) ?? mine.find((p) => p.focused) ?? mine[0];\n"
                "  return lead ? tabDisplayName(tab, lead, { folder: lead.cwd, home: '/fixture/user' }) : (tab.name ?? '');\n"
                "};\n"
                "export const place = (s) => s?.folder || '';\n"
                "export const openView = () => {};\n"
                "export const mKeyOf = (m) => m || 'local';\n"
                "export const normHidden = () => ({ machines: new Set(), spaces: new Set(), tabs: new Set() });\n"
                "export const isMachineHidden = () => false;\n"
                "export const isSpaceHidden = () => false;\n"
                "export const isTabHidden = () => false;\n"
                "export const patchHidden = (c) => c;\n"
                "export const getHidden = () => ({ machines: [], spaces: [], tabs: [] });\n"
                "export const updateHidden = () => {};\n"
                "export const hasMod = async () => false;\n"
                "export const paneAttention = () => null;\n"
                "export const tabAttention = () => null;\n"
                "export const spaceAttention = () => null;\n"
                "export const getDismissed = () => ({});\n"
                "export const terminalsByAddress = () => new Map();\n"
                + KIT_HELPERS_JS,
                encoding="utf-8",
            )
            code = (
                f'import Sessions from "{(mod_dir / "main.js").as_uri()}";\n'
                f'import {{ elements }} from "{(mod_dir / "gpui-kit.js").as_uri()}";\n'
                f'import {{ state }} from "{(mod_dir / "herdr.js").as_uri()}";\n'
                "globalThis.localStorage = { getItem: () => null, setItem() {} };\n"
                "const cx = { focus_handle: () => ({ focus() {} }), spawn: () => {}, timer: { every: () => {}, after: () => {} }, notify: () => {}, stop_propagation: () => {} };\n"
                + script_body
            )
            res = subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            return json.loads(res.stdout)

    def test_pane_rename_uses_pane_rename_command_via_f2_double_click_command_and_menu(self):
        got = self._run_sessions_real_names("""
            state.spaces = [
              { id: 'sp1', name: 'demo-app', folder: '/srv/a', machine: null, active: true, tabs: [
                { id: 'tb1', name: 'reviewer', named: true, active: true, index: 1 },
                { id: 'tb2', name: 'dev', named: true, active: false, index: 2 },
              ] },
              { id: 'sp2', name: 'solo', folder: '/srv/b', machine: null, active: false, tabs: [
                { id: 'tb3', name: '1', named: false, active: true, index: 1 },
              ] },
            ];
            state.panes = [
              { pane: 'p1', tab: 'tb1', terminal: 't1', title: 'MAIN', name: null, cwd: '/srv/a', program: { name: 'agent', agent: true } },
              { pane: 'p2', tab: 'tb1', terminal: 't2', title: 'MAIN', name: 'worker-b', cwd: '/srv/a', program: { name: 'agent', agent: true } },
              { pane: 'p3', tab: 'tb2', terminal: 't3', title: 'dev', name: null, cwd: '/srv/a', program: { name: 'zsh', shell: true } },
              { pane: 'p4', tab: 'tb3', terminal: 't4', title: 'solo', name: null, cwd: '/srv/b', program: { name: 'zsh', shell: true } },
            ];
            const view = new Sessions();
            view.init({}, cx);
            view.render(cx);

            // Command rename on pane, tab, space.
            view.lastAct = {};
            view.command('rename:p:p2', cx);
            view.lastAct = {};
            view.command('rename:t:tb1', cx);
            view.lastAct = {};
            view.command('rename:s:sp1', cx);
            const byCmd = [...state.runs];

            // F2 on pane row -> pane.rename.
            state.runs.length = 0;
            view.cursor = 'p:p1';
            view.lastAct = {};
            view.key({ keystroke: 'f2' }, cx);
            const byF2 = [...state.runs];

            // Double-click on pane row -> pane.rename.
            state.runs.length = 0;
            for (const fn of elements.get('row-p:p2').down.left) fn({ click_count: 2 }, cx);
            const byDbl = [...state.runs];

            // Context menus.
            const paneRename = view.menuItems(view.byKey.get('p:p2')).find((i) => i.command === 'pane.rename') ?? null;
            const tabSingleRenamePane = view.menuItems(view.byKey.get('t:tb2')).find((i) => i.command === 'pane.rename') ?? null;
            const tabMultiRenamePane = view.menuItems(view.byKey.get('t:tb1')).find((i) => i.command === 'pane.rename') ?? null;
            const spaceSingleRenamePane = view.menuItems(view.byKey.get('s:sp2')).find((i) => i.command === 'pane.rename') ?? null;
            console.log(JSON.stringify({ byCmd, byF2, byDbl, paneRename, tabSingleRenamePane, tabMultiRenamePane, spaceSingleRenamePane }));
        """)
        self.assertEqual(got["byCmd"], [
            ["pane.rename", {"pane": "p2"}],
            ["tab.rename", {"id": "tb1"}],
            ["space.rename", {"id": "sp1"}],
        ])
        self.assertEqual(got["byF2"], [["pane.rename", {"pane": "p1"}]])
        self.assertEqual(got["byDbl"], [["pane.rename", {"pane": "p2"}]])
        self.assertEqual(got["paneRename"], {"label": "Rename…", "icon": "rename", "command": "pane.rename", "args": {"pane": "p2"}, "kbd": "f2"})
        self.assertEqual(got["tabSingleRenamePane"], {"label": "Rename pane…", "icon": "rename", "command": "pane.rename", "args": {"pane": "p3"}})
        self.assertIsNone(got["tabMultiRenamePane"])
        self.assertEqual(got["spaceSingleRenamePane"], {"label": "Rename pane…", "icon": "rename", "command": "pane.rename", "args": {"pane": "p4"}})

    def test_renamed_panes_render_filter_and_reveal_across_all_topologies(self):
        got = self._run_sessions_real_names("""
            const AGENT = { name: 'agent', agent: true };
            state.spaces = [
              { id: 'sp-multi', name: 'multi-sp', folder: '/srv/m', machine: null, active: true, tabs: [
                { id: 'tb-split', name: 'reviewer', named: true, active: true, index: 1 },
                { id: 'tb-named', name: 'dev', named: true, active: false, index: 2 },
                { id: 'tb-unnamed', name: '3', named: false, active: false, index: 3 },
              ] },
              { id: 'sp-single', name: 'solo-sp', folder: '/srv/s', machine: null, active: false, tabs: [
                { id: 'tb-solo', name: '1', named: false, active: true, index: 1 },
              ] },
            ];
            state.panes = [
              { pane: 'p-a', tab: 'tb-split', terminal: 't1', title: 'MAIN', name: 'reviewer', cwd: '/srv/m', program: AGENT },
              { pane: 'p-b', tab: 'tb-split', terminal: 't2', title: 'MAIN', name: 'coder-pane', cwd: '/srv/m', program: AGENT },
              { pane: 'p-named', tab: 'tb-named', terminal: 't3', title: 'MAIN', name: 'dev-runner', cwd: '/srv/m', program: AGENT },
              { pane: 'p-unnamed', tab: 'tb-unnamed', terminal: 't4', title: 'MAIN', name: 'unnamed-tab-pane', cwd: '/srv/m', program: AGENT },
              { pane: 'p-solo', tab: 'tb-solo', terminal: 't5', title: 'MAIN', name: 'solo-worker', cwd: '/srv/s', program: AGENT },
            ];
            const view = new Sessions();
            view.init({}, cx);
            view.foldAll(true);
            view.render(cx);

            const m = view.model();
            const labels = {
              pA: m.byKey.get('p:p-a')?.label ?? null,
              pB: m.byKey.get('p:p-b')?.label ?? null,
              tNamed: { label: m.byKey.get('t:tb-named')?.label ?? null, secondary: m.byKey.get('t:tb-named')?.secondary ?? null },
              tUnnamed: { label: m.byKey.get('t:tb-unnamed')?.label ?? null, secondary: m.byKey.get('t:tb-unnamed')?.secondary ?? null },
              sSoloRepsPane: m.byKey.get('s:sp-single')?.reps?.pane ?? null,
              pSolo: m.byKey.get('p:p-solo')?.label ?? null,
            };

            // Filter matches secondary renamed pane on a single-pane named tab.
            view.setFilter('dev-runner');
            const filterNamed = view.flatten(view.model()).filter((r) => r.node).map((r) => ({ key: r.key, match: r.node.match, secHits: r.node.secondaryHits ?? [] }));

            // Filter matches renamed pane under single-pane single-tab space.
            view.setFilter('solo-worker');
            const filterSolo = view.flatten(view.model()).filter((r) => r.node).map((r) => ({ key: r.key, match: r.node.match }));

            // Clear filter, collapse sp-single, then reveal focused p-solo -> must expand sp-single and target p:p-solo.
            view.setFilter('');
            view.foldAll(false);
            state.focused = { space: 'sp-single', tab: 'tb-solo', pane: 'p-solo', terminal: 't5' };
            view.reveal(true);
            const revealTarget = view.pendingReveal?.key ?? null;
            const soloOpened = Boolean(view.open['s:sp-single']);

            console.log(JSON.stringify({ labels, filterNamed, filterSolo, revealTarget, soloOpened }));
        """)
        self.assertEqual(got["labels"], {
            "pA": "reviewer",
            "pB": "coder-pane",
            "tNamed": {"label": "dev", "secondary": "dev-runner"},
            "tUnnamed": {"label": "unnamed-tab-pane", "secondary": None},
            "sSoloRepsPane": None,
            "pSolo": "solo-worker",
        })
        self.assertIn("t:tb-named", [r["key"] for r in got["filterNamed"] if r["match"]])
        named_row = next(r for r in got["filterNamed"] if r["key"] == "t:tb-named")
        self.assertTrue(len(named_row["secHits"]) > 0)
        self.assertIn("p:p-solo", [r["key"] for r in got["filterSolo"] if r["match"]])
        self.assertEqual(got["revealTarget"], "p:p-solo")
        self.assertTrue(got["soloOpened"])

if __name__ == "__main__":
    unittest.main()
