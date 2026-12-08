"""mods/ob-status: the main-slot footer renders only the high-level agent overview."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from node_stub import KIT_HELPERS_JS, call_module, local_imports, run_module

ROOT = home_guard.ROOT
MOD_DIR = os.path.join(ROOT, "mods", "ob-status")
MAIN = os.path.join(MOD_DIR, "main.js")
FIT = os.path.join(MOD_DIR, "fit.js")


def read_main():
    with open(MAIN, encoding="utf-8") as f:
        return f.read()


def fit_plan(payload):
    return call_module(FIT, "F", "return F.statusLayout(P);", payload=payload)


def render_status(scenario):
    """Run mods/ob-status/main.js under node with stand-in gpui/herdr/kit modules."""
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        shutil.copy(FIT, p / "fit.js")
        src = local_imports(read_main())
        (p / "main.js").write_text(src, encoding="utf-8")
        (p / "gpui-kit.js").write_text(
            "export class View {}\n"
            "function mk(kind) {\n"
            "  const node = { _kind: kind, _id: null, _styles: [], _tooltip: null, _children: [], _onClick: null, _onSize: null };\n"
            "  const api = new Proxy(node, {\n"
            "    get(t, prop) {\n"
            "      if (prop in t) return t[prop];\n"
            "      if (prop === 'id') return (v) => { t._id = v; return api; };\n"
            "      if (prop === 'tooltip') return (v) => { t._tooltip = v; return api; };\n"
            "      if (prop === 'child') return (c) => { if (c != null) t._children.push(c); return api; };\n"
            "      if (prop === 'children') return (cs) => { for (const c of cs ?? []) if (c != null) t._children.push(c); return api; };\n"
            "      if (prop === 'when') return (cond, fn) => (cond ? fn(api) : api);\n"
            "      if (prop === 'on_click') return (fn) => { t._onClick = fn; return api; };\n"
            "      if (prop === 'on_size_change') return (fn) => { t._onSize = fn; return api; };\n"
            "      return (...args) => { t._styles.push(args.length ? `${String(prop)}(${args.map((a) => typeof a === 'function' ? 'fn' : JSON.stringify(a)).join(',')})` : String(prop)); return api; };\n"
            "    },\n"
            "  });\n"
            "  return api;\n"
            "}\n"
            "export function div() { return mk('div'); }\n",
            encoding="utf-8",
        )
        (p / "gpui-base.js").write_text(
            "import { div } from './gpui-kit.js';\n"
            "export function h_flex() { const d = div(); d._kind = 'h_flex'; return d; }\n",
            encoding="utf-8",
        )
        (p / "herdr.js").write_text(
            "const S = globalThis.__SCENARIO__;\n"
            "export const runs = [];\n"
            "export function agents() { return S.agents ?? []; }\n"
            "export function panes() { return S.panes ?? []; }\n"
            "export function spaces() { return S.spaces ?? []; }\n"
            "export function terminals() { return S.terminals ?? []; }\n"
            "export function run(cmd, args) { runs.push(args === undefined ? cmd : [cmd, args]); }\n"
            "export function nextCommand() { return new Promise(() => {}); }\n"
            "export function settings() { return { zoom: S.zoom ?? 1 }; }\n"
            "export function notify() {}\n"
            "export function shared(k) { return (S.shared ?? {})[k]; }\n",
            encoding="utf-8",
        )
        (p / "kit.js").write_text(
            "import { div } from './gpui-kit.js';\n"
            "const S0 = globalThis.__SCENARIO__;\n"
            "export const S = { radius: 4, iconSm: 14, iconXs: 12, textXs: 11 };\n"
            "export function tc() { return { hover: '#1', foreground: '#2', blocked: '#3', dim: '#4', muted: '#5', chrome: '#6', border: '#7' }; }\n"
            "export function icon(name, size) { return div().id(`icon:${name}`).child(`icon:${name}:${size}`); }\n"
            "export function statusMark(s, size) { return div().id(`mark:${s}`).child(`mark:${s}:${size}`); }\n"
            "export function normStatus(s) { return s; }\n"
            "export function current() { return { cwd: '' }; }\n"
            "export function place() { return ''; }\n"
            "export function copyText() {}\n"
            "export function mainAgents(list) { return list; }\n"
            "export function placedTerminals() { return new Set(); }\n"
            "export function machineOf() { return null; }\n"
            "export function machineLabel(m) { return m || 'Local'; }\n"
            "export function ago() { return '1m'; }\n"
            "export function feed() { return S0.feed ?? null; }\n"
            "export function terminalsByAddress() { return new Map(); }\n"
            "export function agentAttention(a) { return a.status; }\n"
            "export function attentionCounts(list) {\n"
            "  const out = { blocked: 0, working: 0, done: 0, idle: 0 };\n"
            "  for (const s of list) if (s in out) out[s] += 1;\n"
            "  return out;\n"
            "}\n"
            "export function getDismissed() { return {}; }\n"
            "export function normHidden(h) { return h ?? {}; }\n"
            "export function isMachineHidden() { return false; }\n"
            "export function isSpaceHidden() { return false; }\n"
            "export function isTabHidden() { return false; }\n"
            "export function getHidden() { return {}; }\n"
            "export function isLogoShown() { return S0.logoShown ?? true; }\n"
            + KIT_HELPERS_JS,
            encoding="utf-8",
        )
        code = (
            f"globalThis.__SCENARIO__ = {json.dumps(scenario)};\n"
            f"const {{ default: Status }} = await import({json.dumps((p / 'main.js').as_uri())});\n"
            f"const {{ runs }} = await import({json.dumps((p / 'herdr.js').as_uri())});\n"
            "const view = new Status();\n"
            "let notified = 0;\n"
            "const cx = { spawn() {}, notify() { notified += 1; } };\n"
            "view.init({}, cx);\n"
            "let tree = view.render(cx);\n"
            "if (globalThis.__SCENARIO__.resizeWidth != null && tree._onSize) {\n"
            "  tree._onSize({ width: globalThis.__SCENARIO__.resizeWidth, height: 26 }, cx);\n"
            "  tree = view.render(cx);\n"
            "}\n"
            "if (globalThis.__SCENARIO__.afterZoom != null) {\n"
            "  globalThis.__SCENARIO__.zoom = globalThis.__SCENARIO__.afterZoom;\n"
            "  tree = view.render(cx);\n"
            "}\n"
            "function findById(node, id) {\n"
            "  if (!node || typeof node !== 'object') return null;\n"
            "  if (node._id === id) return node;\n"
            "  for (const c of node._children ?? []) { const m = findById(c, id); if (m) return m; }\n"
            "  return null;\n"
            "}\n"
            "for (const id of globalThis.__SCENARIO__.clickIds ?? []) {\n"
            "  findById(tree, id)?._onClick?.();\n"
            "}\n"
            "function texts(node) {\n"
            "  if (typeof node === 'string') return [node];\n"
            "  if (!node || typeof node !== 'object') return [];\n"
            "  return (node._children ?? []).flatMap(texts);\n"
            "}\n"
            "function serialize(node) {\n"
            "  if (typeof node !== 'object' || !node) return node;\n"
            "  return {\n"
            "    kind: node._kind, id: node._id, styles: node._styles, tooltip: node._tooltip,\n"
            "    hasOnSize: Boolean(node._onSize),\n"
            "    children: (node._children ?? []).map(serialize),\n"
            "  };\n"
            "}\n"
            "const stateLogs = [];\n"
            "const origLog = console.log;\n"
            "console.log = (m) => stateLogs.push(String(m));\n"
            "view.command('state', cx);\n"
            "console.log = origLog;\n"
            "console.log(JSON.stringify({\n"
            "  notified, runs, texts: texts(tree), tree: serialize(tree),\n"
            "  snapshot: view.snapshot(), stateLogs,\n"
            "}));\n"
        )
        return run_module(code)


def find_node(tree, node_id):
    if not isinstance(tree, dict):
        return None
    if tree.get("id") == node_id:
        return tree
    for child in tree.get("children", []):
        hit = find_node(child, node_id)
        if hit is not None:
            return hit
    return None


def node_texts(node):
    if isinstance(node, str):
        return [node]
    if not isinstance(node, dict):
        return []
    out = []
    for child in node.get("children", []):
        out.extend(node_texts(child))
    return out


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


class StatusLayoutFit(unittest.TestCase):
    LABELS = {
        "blocked": "1 needs you",
        "working": "1 working",
        "done": "1 done",
        "idle": "1 idle",
    }

    def test_wide_bar_keeps_full_logo_and_verbose_labels(self):
        plan = fit_plan({
            "width": 770, "zoom": 1.0, "logoShown": True,
            "present": ["blocked", "working", "done", "idle"],
            "counts": {"blocked": 1, "working": 1, "done": 1, "idle": 1},
            "labels": self.LABELS, "hasAlert": True, "zoomPct": 110,
        })
        self.assertEqual(plan["logoMode"], "full")
        self.assertEqual(plan["agentsMode"], "full")
        self.assertLessEqual(plan["estimatedWidth"], plan["avail"])

    def test_narrow_960_center_at_100_zoom_compacts_agents_to_prevent_clipping(self):
        plan = fit_plan({
            "width": 290, "zoom": 1.0, "logoShown": True,
            "present": ["blocked", "working", "idle"],
            "counts": {"blocked": 1, "working": 1, "idle": 1},
            "labels": self.LABELS, "hasAlert": False, "zoomPct": 100,
        })
        self.assertEqual(plan["agentsMode"], "compact")
        self.assertEqual(plan["logoMode"], "full")
        self.assertLessEqual(plan["estimatedWidth"], plan["avail"])

    def test_narrow_960_center_at_110_zoom_fits_compact_counts_and_zoom_badge(self):
        plan = fit_plan({
            "width": 290, "zoom": 1.1, "logoShown": True,
            "present": ["blocked", "working", "idle"],
            "counts": {"blocked": 1, "working": 1, "idle": 1},
            "labels": self.LABELS, "hasAlert": False, "zoomPct": 110,
        })
        self.assertEqual(plan["agentsMode"], "compact")
        self.assertIn(plan["logoMode"], ("full", "icon"))
        self.assertLessEqual(plan["estimatedWidth"], plan["avail"])

    def test_narrow_bar_with_all_four_counts_alert_and_zoom_degrades_logo_before_clipping(self):
        plan = fit_plan({
            "width": 290, "zoom": 1.1, "logoShown": True,
            "present": ["blocked", "working", "done", "idle"],
            "counts": {"blocked": 1, "working": 1, "done": 1, "idle": 1},
            "labels": self.LABELS, "hasAlert": True, "zoomPct": 110,
        })
        self.assertEqual(plan["agentsMode"], "compact")
        self.assertEqual(plan["logoMode"], "icon")
        self.assertLessEqual(plan["estimatedWidth"], plan["avail"])

    def test_ultra_narrow_bar_drops_logo_to_preserve_counts_alert_and_zoom(self):
        plan = fit_plan({
            "width": 200, "zoom": 1.0, "logoShown": True,
            "present": ["blocked", "working", "done", "idle"],
            "counts": {"blocked": 1, "working": 1, "done": 1, "idle": 1},
            "labels": self.LABELS, "hasAlert": True, "zoomPct": 110,
        })
        self.assertEqual(plan["agentsMode"], "compact")
        self.assertEqual(plan["logoMode"], "none")
        self.assertLessEqual(plan["estimatedWidth"], plan["avail"])

    def test_unmeasured_initial_render_defaults_to_full_wide_layout(self):
        plan = fit_plan({
            "width": 0, "zoom": 1.0, "logoShown": True,
            "present": ["blocked", "working", "idle"],
            "counts": {"blocked": 1, "working": 1, "idle": 1},
            "labels": self.LABELS, "hasAlert": False, "zoomPct": 100,
        })
        self.assertEqual(plan["logoMode"], "full")
        self.assertEqual(plan["agentsMode"], "full")

    def test_zoom_increase_at_fixed_width_recomputes_logical_room(self):
        base = {
            "width": 440, "logoShown": True,
            "present": ["blocked", "working", "idle"],
            "counts": {"blocked": 1, "working": 1, "idle": 1},
            "labels": self.LABELS, "hasAlert": False, "zoomPct": 100,
        }
        wide_enough = fit_plan({**base, "zoom": 1.0, "zoomPct": 100})
        zoomed_in = fit_plan({**base, "zoom": 1.4, "zoomPct": 140})
        self.assertEqual(wide_enough["agentsMode"], "full")
        self.assertEqual(zoomed_in["agentsMode"], "compact")

    def test_zero_active_degrades_logo_before_shortening_label(self):
        plan = fit_plan({
            "width": 170, "zoom": 1.0, "logoShown": True,
            "present": [], "counts": {}, "labels": {},
            "hasAlert": True, "zoomPct": 110,
        })
        self.assertEqual(plan["agentsMode"], "full")
        self.assertEqual(plan["logoMode"], "icon")
        self.assertLessEqual(plan["estimatedWidth"], plan["avail"])


class StatusRender(unittest.TestCase):
    THREE_AGENTS = [
        {"address": "t5", "status": "blocked"},
        {"address": "t7", "status": "working"},
        {"address": "t4", "status": "idle"},
    ]

    def test_narrow_render_compacts_agents_and_pins_alert_and_zoom(self):
        res = render_status({
            "agents": self.THREE_AGENTS,
            "zoom": 1.0,
            "resizeWidth": 290,
            "afterZoom": 1.1,
            "logoShown": True,
            "feed": {"scriptError": "scanner failed", "machines": {}},
            "clickIds": ["vaultr-logo", "agents", "zoom"],
        })
        self.assertEqual(res["notified"], 1)
        root = res["tree"]
        self.assertTrue(root["hasOnSize"])
        agents_node = find_node(root, "agents")
        alert_node = find_node(root, "feed-alert")
        zoom_node = find_node(root, "zoom")
        self.assertIsNotNone(agents_node)
        self.assertIsNotNone(alert_node)
        self.assertIsNotNone(zoom_node)

        # Compact labels: numbers only, no mid-word verbose labels clipped.
        agent_texts = [t for t in node_texts(agents_node) if not t.startswith("mark:")]
        self.assertEqual(agent_texts, ["1", "1", "1"])
        self.assertIn("1 needs you", agents_node["tooltip"])
        self.assertIn("1 working", agents_node["tooltip"])
        self.assertIn("1 idle", agents_node["tooltip"])

        # Right-edge high-priority badges stay non-shrinking while agents can yield.
        self.assertIn("flex_none", alert_node["styles"])
        self.assertIn("flex_none", zoom_node["styles"])
        self.assertEqual(node_texts(zoom_node), ["110%"])
        self.assertIn("min_w(0)", agents_node["styles"])
        self.assertIn("flex_shrink(1)", agents_node["styles"])
        self.assertIn("overflow_hidden", agents_node["styles"])

        # All click targets remain wired.
        self.assertEqual(res["runs"], [
            "ob-tabs.settings:appearance",
            "ob-tabs.open:ob-agents",
            "app.zoom_reset",
        ])

        # ob-status.state stays intact.
        self.assertEqual(res["snapshot"]["zoomPct"], 110)
        self.assertEqual(res["snapshot"]["counts"], {"blocked": 1, "working": 1, "done": 0, "idle": 1})
        self.assertTrue(res["snapshot"]["logoShown"])
        self.assertEqual(res["snapshot"]["feedError"], "scanner failed")
        self.assertEqual(len(res["stateLogs"]), 1)
        self.assertTrue(res["stateLogs"][0].startswith("ob-status: state "))

    def test_wide_render_preserves_verbose_agent_labels_and_wordmark(self):
        res = render_status({
            "agents": self.THREE_AGENTS,
            "zoom": 1.0,
            "resizeWidth": 770,
            "logoShown": True,
        })
        root = res["tree"]
        logo_node = find_node(root, "vaultr-logo")
        agents_node = find_node(root, "agents")
        self.assertIn("Vaultr", node_texts(logo_node))
        agent_texts = [t for t in node_texts(agents_node) if not t.startswith("mark:")]
        self.assertEqual(agent_texts, ["1 needs you", "1 working", "1 idle"])
        self.assertEqual(agents_node["tooltip"], "Open Agents")

    def test_scheduled_idle_agent_renders_as_working_through_real_kit(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            kit_dir = Path(ROOT, "kit")
            for f in kit_dir.glob("*.js"):
                txt = f.read_text(encoding="utf-8")
                if f.name == "kit.js":
                    txt = local_imports(txt)
                (p / f.name).write_text(txt, encoding="utf-8")
            shutil.copy(FIT, p / "fit.js")
            (p / "main.js").write_text(local_imports(read_main()), encoding="utf-8")
            (p / "gpui-kit.js").write_text(
                "export class View {}\n"
                "const el = () => new Proxy(() => el(), { get: () => el });\n"
                "export const div = el, svg = el, image = el;\n",
                encoding="utf-8",
            )
            (p / "gpui-base.js").write_text(
                "const el = () => new Proxy(() => el(), { get: () => el });\n"
                "export const h_flex = el, v_flex = el;\n",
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
                "export const nextCommand = () => new Promise(() => {});\n"
                "export const settings = () => ({ zoom: 1 });\n"
                "export const notify = () => {};\n",
                encoding="utf-8",
            )
            scenario = {
                "agents": [
                    {"address": "t_cron", "pane": "p1", "tab": "tb1", "space": "sp1", "status": "idle"},
                    {"address": "t_idle", "pane": "p2", "tab": "tb2", "space": "sp1", "status": "idle"},
                    {"address": "t_blk", "pane": "p3", "tab": "tb3", "space": "sp1", "status": "blocked"},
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
                f"globalThis.__SCENARIO__ = {json.dumps(scenario)};\n"
                f"const {{ default: Status }} = await import({json.dumps((p / 'main.js').as_uri())});\n"
                "const view = new Status();\n"
                "view.init({}, { spawn() {}, notify() {} });\n"
                "console.log(JSON.stringify(view.snapshot().counts));\n"
            )
            got = run_module(code)
            self.assertEqual(got, {"blocked": 1, "working": 1, "done": 0, "idle": 1})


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
