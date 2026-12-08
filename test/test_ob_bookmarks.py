"""mods/ob-bookmarks: live status resolution for bookmarked terminals, including unplaced/background terminals."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from node_stub import local_imports, run_module

ROOT = home_guard.ROOT
MOD = Path(ROOT, "mods", "ob-bookmarks")
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node is not installed")
class EffectiveStatusBookmarks(unittest.TestCase):
    """Unplaced/background and placed terminal bookmarks both resolve status through effectiveStatus()."""

    def test_scheduled_idle_background_terminal_resolves_working_while_blocked_stays_blocked(self):
        with tempfile.TemporaryDirectory(prefix="ob-bookmarks-eff-") as tmp:
            p = Path(tmp)
            kit_dir = Path(ROOT, "kit")
            for f in kit_dir.glob("*.js"):
                txt = f.read_text(encoding="utf-8")
                if f.name == "kit.js":
                    txt = local_imports(txt)
                (p / f.name).write_text(txt, encoding="utf-8")
            (p / "main.js").write_text(local_imports((MOD / "main.js").read_text(encoding="utf-8")), encoding="utf-8")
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
                "export const layout = () => ({});\n"
                "export const shared = (k) => (S.shared ?? {})[k];\n"
                "export const setShared = () => {};\n"
                "export const keys = () => [];\n"
                "export const spaces = () => S.spaces ?? [];\n"
                "export const agents = () => [];\n"
                "export const terminals = () => S.terminals ?? [];\n"
                "export const panes = () => S.panes ?? [];\n"
                "export const focused = () => null;\n"
                "export const home = () => '/srv/home';\n"
                "export const appHome = () => '/app';\n"
                "export const readTextFile = async () => null;\n"
                "export const window = () => ({ platform: 'linux' });\n"
                "export const props = () => ({ slot: 'ob-bookmarks' });\n"
                "export const nextCommand = () => new Promise(() => {});\n"
                "export const settings = () => ({ zoom: 1 });\n",
                encoding="utf-8",
            )
            scenario = {
                "spaces": [{"id": "sp1", "name": "work", "tabs": [{"id": "tb1", "name": "tab1"}]}],
                "panes": [{"pane": "p_placed", "tab": "tb1", "terminal": "t_placed", "status": "idle"}],
                "terminals": [
                    {"address": "t_placed", "state": "live", "status": "idle"},
                    {"address": "t_bg_cron", "state": "live", "status": "idle", "name": "bg-cron"},
                    {"address": "t_bg_blk", "state": "live", "status": "blocked", "name": "bg-blk"},
                ],
                "shared": {
                    "ob.subagents": {
                        "v": 2,
                        "providers": {"alpha": {"id": "alpha", "name": "Alpha", "noun": "Alpha agent", "caps": ["title"]}},
                        "terms": {
                            "t_placed": {"provider": "alpha", "scheduled": 1},
                            "t_bg_cron": {"provider": "alpha", "scheduled": 1},
                            "t_bg_blk": {"provider": "alpha", "scheduled": 1},
                        },
                        "runs": [],
                        "subagents": [],
                    },
                },
            }
            code = (
                "globalThis.localStorage = { getItem: () => null, setItem: () => {} };\n"
                f"globalThis.__SCENARIO__ = {json.dumps(scenario)};\n"
                f"const {{ default: Bookmarks }} = await import({json.dumps((p / 'main.js').as_uri())});\n"
                "const view = new Bookmarks();\n"
                "const cx = { focus_handle: () => ({ focus() {} }), spawn() {}, notify() {} };\n"
                "view.init({}, cx);\n"
                "const ctx = view.ctx();\n"
                "console.log(JSON.stringify({\n"
                "  placed: view.resolve({ kind: 'terminal', id: 't_placed', label: 'P' }, ctx).status,\n"
                "  bgCron: view.resolve({ kind: 'terminal', id: 't_bg_cron', label: 'BG' }, ctx).status,\n"
                "  bgBlk: view.resolve({ kind: 'terminal', id: 't_bg_blk', label: 'BLK' }, ctx).status,\n"
                "}));\n"
            )
            got = run_module(code)
            self.assertEqual(got, {"placed": "working", "bgCron": "working", "bgBlk": "blocked"})


if __name__ == "__main__":
    unittest.main()
