"""mods/ob-footer: the Machines menu opens above the footer trigger button (not over it), closes any prior
Machines menu overlay so repeated triggers never stack duplicates, and suppresses the trigger button's
tooltip while pressed until the next hover transition on the button."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import json
import tempfile
import unittest
from pathlib import Path
from node_stub import NODE, call_module, local_imports, run_module

ROOT = home_guard.ROOT
ANCHOR = Path(ROOT, "mods", "ob-footer", "anchor.js")


@unittest.skipUnless(NODE, "node is not installed")
class MenuAnchor(unittest.TestCase):
    def _height(self, items, title=None):
        return call_module(
            ANCHOR,
            "m",
            "return m.menuHeight(P.items, P.title);",
            {"items": items, "title": title},
        )

    def _above(self, bounds, height, gap=None):
        if gap is None:
            return call_module(
                ANCHOR,
                "m",
                "return m.menuAboveAnchor(P.bounds, P.height);",
                {"bounds": bounds, "height": height},
                undefined_as_null=True,
            )
        return call_module(
            ANCHOR,
            "m",
            "return m.menuAboveAnchor(P.bounds, P.height, P.gap);",
            {"bounds": bounds, "height": height, "gap": gap},
            undefined_as_null=True,
        )

    def test_menu_height_matches_open_menu_math(self):
        # Empty / null lists: base vertical padding of 10px (+26px with title).
        self.assertEqual(self._height([]), 10)
        self.assertEqual(self._height(None), 10)
        self.assertEqual(self._height([], "Machines"), 36)

        # Typical Machines menu: 2 rows + separator + 2 rows + title -> 10 + 30*4 + 9 + 26 = 165.
        items = [
            {"label": "This computer"},
            {"label": "New space there"},
            None,
            {"separator": True},
            {"label": "Add machine…"},
            {"label": "Machines settings"},
        ]
        self.assertEqual(self._height(items), 139)
        self.assertEqual(self._height(items, "Machines"), 165)

        # Cap at 560px matching kit/kit.js:openMenu.
        many = [{"label": f"Machine {i}"} for i in range(30)]
        self.assertEqual(self._height(many, "Machines"), 560)
        self.assertEqual(self._height(many), 560)

    def test_menu_above_anchor_positions_above_trigger(self):
        # Button at (8, 866) with menu height 165 -> y = 866 - 165 - gap.
        at = self._above({"x": 8, "y": 866, "width": 170, "height": 28}, 165)
        self.assertIsNotNone(at)
        self.assertEqual(at["x"], 8)
        self.assertLessEqual(at["y"] + 165, 866 - 8)
        # Explicit gap override is honored and rounded.
        self.assertEqual(self._above({"x": 12.4, "y": 800.6}, 165, 10), {"x": 12, "y": 626})

    def test_menu_above_anchor_clamps_to_viewport_edges(self):
        # Narrow left edge clamps x >= 4; tall menu / short window clamps y >= 8.
        self.assertEqual(self._above({"x": 0, "y": 400}, 165, 8), {"x": 4, "y": 227})
        self.assertEqual(self._above({"x": -12, "y": 100}, 200, 8), {"x": 4, "y": 8})
        self.assertEqual(self._above({"x": 10, "y": 120}, 560, 8), {"x": 10, "y": 8})

    def test_menu_above_anchor_rejects_missing_or_invalid_bounds(self):
        for bad_bounds in (None, {}, {"x": 10}, {"y": 10}, {"x": "10", "y": 20}):
            self.assertIsNone(self._above(bad_bounds, 165))
        # Non-finite values tested directly in JS.
        res = call_module(
            ANCHOR,
            "m",
            "return ["
            "  m.menuAboveAnchor({ x: NaN, y: 800 }, 165),"
            "  m.menuAboveAnchor({ x: 8, y: Infinity }, 165),"
            "  m.menuAboveAnchor({ x: 8, y: 800 }, NaN),"
            "  m.menuAboveAnchor({ x: 8, y: 800 }, Infinity),"
            "  m.menuAboveAnchor({ x: 8, y: 800 }, null),"
            "];",
        )
        self.assertEqual(res, [None, None, None, None, None])


@unittest.skipUnless(NODE, "node is not installed")
class FooterMenuBehavior(unittest.TestCase):
    """Footer captures #vault bounds on press, anchors Machines menu above #vault, dedupes overlays,
    and suppresses the Switch machine tooltip until the next hover transition on #vault."""

    def _run_footer_script(self, body, throw_on_close=False):
        mod_dir = Path(ROOT, "mods", "ob-footer")
        with tempfile.TemporaryDirectory(prefix="ob-footer-test-") as tmp:
            p = Path(tmp)
            for f in mod_dir.glob("*.js"):
                txt = local_imports(f.read_text(encoding="utf-8"), fs="./fs-stub.js")
                (p / f.name).write_text(txt, encoding="utf-8")
            (p / "fs-stub.js").write_text(
                "export async function unlink() {}\n"
                "export async function readdir() { return []; }\n",
                encoding="utf-8",
            )
            (p / "gpui-kit.js").write_text(
                "export class View {}\n"
                "function makeEl(kind) {\n"
                "  const node = { kind, id: null, tooltip: null, onClick: null, onMouseDown: {}, onHover: null };\n"
                "  const proxy = new Proxy(() => proxy, {\n"
                "    get(_t, prop) {\n"
                "      if (prop === '__node') return node;\n"
                "      if (prop === 'id') return (v) => { node.id = v; globalThis.__BY_ID__[v] = node; return proxy; };\n"
                "      if (prop === 'tooltip') return (v) => { node.tooltip = v; return proxy; };\n"
                "      if (prop === 'on_click') return (fn) => { node.onClick = fn; return proxy; };\n"
                "      if (prop === 'on_mouse_down') return (btn, fn) => { node.onMouseDown[btn] = fn; return proxy; };\n"
                "      if (prop === 'on_hover') return (fn) => { node.onHover = fn; return proxy; };\n"
                "      if (prop === 'when') return (cond, fn) => (cond ? fn(proxy) : proxy);\n"
                "      return () => proxy;\n"
                "    },\n"
                "  });\n"
                "  return proxy;\n"
                "}\n"
                "export const div = () => makeEl('div');\n"
                "export const svg = () => makeEl('svg');\n"
                "export const image = () => makeEl('image');\n",
                encoding="utf-8",
            )
            (p / "gpui-base.js").write_text(
                "import { div } from './gpui-kit.js';\n"
                "export const h_flex = () => div();\n"
                "export const v_flex = () => div();\n",
                encoding="utf-8",
            )
            (p / "herdr.js").write_text(
                "let seq = 0;\n"
                "const live = new Map();\n"
                "const events = [];\n"
                "globalThis.__OVERLAY_EVENTS__ = events;\n"
                "globalThis.__LIVE_OVERLAYS__ = live;\n"
                f"const THROW_ON_CLOSE = {'true' if throw_on_close else 'false'};\n"
                "export const theme = () => ({ background: '#000', foreground: '#fff', muted: '#888', dim: '#666', hover: '#222', border: '#333', chrome: '#111', accent: '#09f', working: '#fa0', blocked: '#f33' });\n"
                "export const run = () => {};\n"
                "export const exec = async () => ({ code: 0, stdout: '', stderr: '' });\n"
                "export const hc = async () => ({ code: 0, stdout: JSON.stringify({ machines: [] }), stderr: '' });\n"
                "export const openOverlay = (spec) => {\n"
                "  const id = `ov-${++seq}`;\n"
                "  live.set(id, spec);\n"
                "  events.push({ op: 'open', id, spec });\n"
                "  return id;\n"
                "};\n"
                "export const closeOverlay = (id) => {\n"
                "  events.push({ op: 'close', id });\n"
                "  live.delete(id);\n"
                "  if (THROW_ON_CLOSE) throw new Error('already closed');\n"
                "  return null;\n"
                "};\n"
                "export const machines = () => [];\n"
                "export const spaces = () => [{ id: 'sp1', name: 'work', active: true, tabs: [{ id: 'tb1', name: 'main', active: true }] }];\n"
                "export const focused = () => ({ space: 'sp1', tab: 'tb1', pane: 'p1' });\n"
                "export const panes = () => [];\n"
                "export const agents = () => [];\n"
                "export const terminals = () => [];\n"
                "export const layout = () => ({ id: 'root', type: 'row', children: [] });\n"
                "export const shared = () => null;\n"
                "export const setShared = () => {};\n"
                "export const keys = () => [];\n"
                "export const settings = () => ({ zoom: 1 });\n"
                "export const notify = () => {};\n"
                "export const readTextFile = async () => null;\n"
                "export const writeTextFile = async () => {};\n"
                "export const home = () => '/srv/home';\n"
                "export const appHome = () => '/app';\n"
                "export const window = () => ({ platform: 'linux', buttons: false });\n"
                "export const nextCommand = () => new Promise(() => {});\n",
                encoding="utf-8",
            )
            code = (
                "globalThis.__BY_ID__ = {};\n"
                "globalThis.localStorage = { getItem: () => null, setItem: () => {} };\n"
                f"import Footer from {(p / 'main.js').as_uri()!r};\n"
                "const v = new Footer();\n"
                "let notifies = 0, stops = 0;\n"
                "const cx = {\n"
                "  spawn() {},\n"
                "  notify() { notifies++; },\n"
                "  stop_propagation() { stops++; },\n"
                "  timer: { every() {}, after() {} },\n"
                "};\n"
                "v.init({}, cx);\n"
                "v.render(cx);\n"
                f"{body}\n"
                "console.log(JSON.stringify({\n"
                "  events: globalThis.__OVERLAY_EVENTS__,\n"
                "  live: [...globalThis.__LIVE_OVERLAYS__.entries()],\n"
                "  notifies,\n"
                "  stops,\n"
                "  vaultTip: globalThis.__BY_ID__['vault']?.tooltip ?? null,\n"
                "  suppressTip: Boolean(v.suppressTip),\n"
                "  vaultBounds: v.vaultBounds ?? null,\n"
                "  extra: globalThis.__EXTRA__ ?? null,\n"
                "}));\n"
            )
            return run_module(code)

    def test_mouse_down_captures_bounds_suppresses_tooltip_and_anchors_menu_above(self):
        res = self._run_footer_script(
            'const initialTip = globalThis.__BY_ID__["vault"]?.tooltip ?? null;\n'
            'const vBtn = globalThis.__BY_ID__["vault"];\n'
            'if (!vBtn?.onMouseDown?.left) throw new Error("missing #vault left on_mouse_down");\n'
            'vBtn.onMouseDown.left({ bounds: { x: 8, y: 866, width: 170, height: 28 } }, cx);\n'
            'v.render(cx);\n'
            'const tipAfterPress = globalThis.__BY_ID__["vault"]?.tooltip ?? null;\n'
            'vBtn.onClick({}, cx);\n'
            'globalThis.__EXTRA__ = { initialTip, tipAfterPress };\n'
        )
        self.assertEqual(res["extra"]["initialTip"], "Switch machine")
        self.assertIsNone(res["extra"]["tipAfterPress"])
        self.assertTrue(res["suppressTip"])
        self.assertEqual(res["stops"], 0, "on_mouse_down must not stop_propagation so on_click still fires")
        self.assertGreaterEqual(res["notifies"], 1)
        self.assertEqual(len(res["live"]), 1)
        spec = res["events"][0]["spec"]
        self.assertEqual(spec["mod"], "ob-menu")
        self.assertEqual(spec["width"], 260)
        self.assertEqual(spec["props"]["title"], "Machines")
        self.assertIn("at", spec)
        self.assertEqual(spec["at"]["x"], 8)
        # Menu bottom sits strictly above the #vault button top (y = 866).
        self.assertLessEqual(spec["at"]["y"] + spec["height"], 866 - 8)

    def test_hover_leave_restores_tooltip(self):
        res = self._run_footer_script(
            'const vBtn = globalThis.__BY_ID__["vault"];\n'
            'if (!vBtn?.onHover) throw new Error("missing #vault on_hover");\n'
            'vBtn.onMouseDown.left({ bounds: { x: 8, y: 866, width: 170, height: 28 } }, cx);\n'
            'v.render(cx);\n'
            'const tipAfterPress = globalThis.__BY_ID__["vault"]?.tooltip ?? null;\n'
            'globalThis.__BY_ID__["vault"].onHover(false, cx);\n'
            'v.render(cx);\n'
            'const tipAfterLeave = globalThis.__BY_ID__["vault"]?.tooltip ?? null;\n'
            'globalThis.__EXTRA__ = { tipAfterPress, tipAfterLeave };\n'
        )
        self.assertIsNone(res["extra"]["tipAfterPress"])
        self.assertEqual(res["extra"]["tipAfterLeave"], "Switch machine")
        self.assertFalse(res["suppressTip"])

    def test_hover_reenter_after_popup_dismiss_restores_tooltip(self):
        # When #vault opens ob-menu and the popup is dismissed with Escape while stationary,
        # GPUI has already dropped hover on #vault, so leaving and re-entering fires only
        # on_hover(true). The tooltip must re-arm on that very first re-enter.
        res = self._run_footer_script(
            'const vBtn = globalThis.__BY_ID__["vault"];\n'
            'if (!vBtn?.onHover) throw new Error("missing #vault on_hover");\n'
            'vBtn.onMouseDown.left({ bounds: { x: 8, y: 866, width: 170, height: 28 } }, cx);\n'
            'v.render(cx);\n'
            'const tipAfterPress = globalThis.__BY_ID__["vault"]?.tooltip ?? null;\n'
            'vBtn.onClick({}, cx);\n'
            'v.render(cx);\n'
            'const tipWhileMenuOpen = globalThis.__BY_ID__["vault"]?.tooltip ?? null;\n'
            'globalThis.__BY_ID__["vault"].onHover(true, cx);\n'
            'v.render(cx);\n'
            'const tipAfterReenter = globalThis.__BY_ID__["vault"]?.tooltip ?? null;\n'
            'globalThis.__EXTRA__ = { tipAfterPress, tipWhileMenuOpen, tipAfterReenter };\n'
        )
        self.assertIsNone(res["extra"]["tipAfterPress"])
        self.assertIsNone(res["extra"]["tipWhileMenuOpen"])
        self.assertEqual(res["extra"]["tipAfterReenter"], "Switch machine")
        self.assertFalse(res["suppressTip"])

    def test_menu_without_bounds_omits_at_and_dedupes_repeated_calls(self):
        res = self._run_footer_script(
            'v.menu();\n'
            'v.menu();\n'
        )
        self.assertEqual(len(res["live"]), 1)
        self.assertEqual([e["op"] for e in res["events"]], ["open", "close", "open"])
        self.assertEqual(res["events"][1]["id"], res["events"][0]["id"])
        self.assertNotIn("at", res["events"][0]["spec"])
        self.assertNotIn("at", res["events"][2]["spec"])

    def test_menu_survives_close_overlay_error_and_reopens(self):
        res = self._run_footer_script(
            'v.menu();\n'
            'v.menu();\n',
            throw_on_close=True,
        )
        self.assertEqual(len(res["live"]), 1)
        self.assertEqual([e["op"] for e in res["events"]], ["open", "close", "open"])
        self.assertEqual(res["live"][0][0], res["events"][2]["id"])


if __name__ == "__main__":
    unittest.main()
