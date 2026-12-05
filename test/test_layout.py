"""layouts/vaultr.json: it parses, its ids are unique, every block names a mod that exists (or one of Herdr's shipped
mods), each stack's active child is one of its children, and the four side stacks hold the panels the README lists."""
import copy
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from node_stub import local_imports

ROOT = home_guard.ROOT
LAYOUT = os.path.join(ROOT, "layouts", "vaultr.json")
MODS = os.path.join(ROOT, "mods")
NODE = shutil.which("node")
# Herdr's own mods, used by the layout but not shipped in mods/
SHIPPED = {"files", "changes"}


def walk(node):
    yield node
    for child in node.get("children") or []:
        yield from walk(child)


def dicts(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from dicts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from dicts(v)


def mod_refs(layout):
    return [d["mod"] for d in dicts(layout) if isinstance(d.get("mod"), str)]


def find(node, node_id):
    return next(n for n in walk(node) if n.get("id") == node_id)


def ancestors(node, target, path=()):
    """The ids from the root down to target's parent (target excluded), or None when target is not under node."""
    if node.get("id") == target.get("id") and node is target:
        return list(path)
    for child in node.get("children") or []:
        found = ancestors(child, target, path + (node.get("id"),))
        if found is not None:
            return found
    return None


def hideable_ids():
    """Every node id kit/kit.js names (NODE), except the ones no toggle or Zen hides: the centre column, the tab
    bar and the tab area. ob-tabs' Zen and the side toggles hide only nodes named there (N = NODE)."""
    with open(os.path.join(ROOT, "kit", "kit.js"), encoding="utf-8") as f:
        src = f.read()
    block = re.search(r"export const NODE = \{(.*?)\};", src, re.S).group(1)
    return set(re.findall(r'"(ob-[a-z-]+)"', block)) - {"ob-center", "ob-tabbar", "ob-main"}


def run_kit(body, layout_tree=None):
    folder = tempfile.mkdtemp(prefix="kit-layout-")
    try:
        for fp in Path(ROOT, "kit").glob("*.js"):
            text = fp.read_text(encoding="utf-8")
            if fp.name == "kit.js":
                text = local_imports(text)
            (Path(folder) / fp.name).write_text(text, encoding="utf-8")
        (Path(folder) / "gpui-kit.js").write_text(
            "const el = () => new Proxy(() => el(), { get: () => el }); export const div = el, svg = el, image = el;\n",
            encoding="utf-8",
        )
        (Path(folder) / "gpui-base.js").write_text(
            "const el = () => new Proxy(() => el(), { get: () => el }); export const h_flex = el, v_flex = el;\n",
            encoding="utf-8",
        )
        (Path(folder) / "herdr.js").write_text(
            f"const LAYOUT = {json.dumps(layout_tree or {})};\n"
            "export const theme = () => ({});\n"
            "export const run = () => {};\n"
            "export const exec = async () => ({ code: 0, stdout: '' });\n"
            "export const openOverlay = () => {};\n"
            "export const closeOverlay = () => {};\n"
            "export const layout = () => LAYOUT;\n"
            "export const shared = () => undefined;\n"
            "export const setShared = () => {};\n"
            "export const keys = () => [];\n"
            "export const spaces = () => [];\n"
            "export const agents = () => [];\n"
            "export const terminals = () => [];\n"
            "export const panes = () => [];\n"
            "export const focused = () => null;\n"
            "export const home = () => '/srv/home';\n"
            "export const appHome = () => '/app';\n"
            "export const readTextFile = async () => null;\n"
            "export const window = () => ({ platform: 'linux' });\n",
            encoding="utf-8",
        )
        script = (
            f'import * as K from "{(Path(folder) / "kit.js").as_uri()}";\n'
            f'const r = (() => {{ {body} }})();\n'
            'console.log(JSON.stringify(r));\n'
        )
        out = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
        if out.returncode != 0:
            raise AssertionError(out.stderr.strip() or "node failed")
        return json.loads(out.stdout)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


class Layout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(LAYOUT, encoding="utf-8") as f:
            cls.layout = json.load(f)

    def test_parses_and_has_its_preview(self):
        self.assertEqual(self.layout["id"], "root")
        self.assertTrue(os.path.isfile(os.path.join(ROOT, self.layout["preview"])))

    def test_node_ids_are_unique(self):
        ids = [d["id"] for d in dicts(self.layout) if "id" in d]
        self.assertEqual(sorted({i for i in ids if ids.count(i) > 1}), [])

    def test_blocks_name_mods(self):
        # ob-main's block is the tab area: it names no mod, its pane header does. Every other block names one.
        no_mod = [n["id"] for n in walk(self.layout) if n.get("type") == "block"
                  and not isinstance((n.get("content") or {}).get("mod"), str)]
        self.assertEqual(no_mod, ["ob-main"])
        for name in mod_refs(self.layout):
            if name in SHIPPED:
                continue
            self.assertTrue(os.path.isfile(os.path.join(MODS, name, "main.js")), f"{name} is not in mods/")

    def test_only_shipped_mods_come_from_outside(self):
        outside = {m for m in mod_refs(self.layout) if not os.path.isdir(os.path.join(MODS, m))}
        self.assertEqual(outside, SHIPPED)

    def test_link_handlers_name_mods_with_rules_and_entry(self):
        handlers = self.layout.get("link_handlers") or []
        self.assertIsInstance(handlers, list)
        self.assertIn("obsidian", handlers)
        for name in handlers:
            manifest_path = os.path.join(MODS, name, "mod.json")
            self.assertTrue(os.path.isfile(manifest_path), f"missing mod.json for link handler {name}")
            with open(manifest_path, encoding="utf-8") as f:
                manifest = json.load(f)
            rules = manifest.get("link_handlers")
            self.assertIsInstance(rules, list, f"{name} mod.json missing link_handlers")
            self.assertTrue(rules, f"{name} mod.json has empty link_handlers")
            entry = os.path.join(MODS, name, "link.js")
            self.assertTrue(os.path.isfile(entry), f"missing link.js for link handler {name}")
            with open(entry, encoding="utf-8") as f:
                self.assertIn("handleLink", f.read(), f"{name}/link.js does not export handleLink")

    def test_stack_active_is_a_child(self):
        stacks = [n for n in walk(self.layout) if n.get("type") == "stack"]
        self.assertEqual(len(stacks), 4)
        for s in stacks:
            ids = [c["id"] for c in s["children"]]
            self.assertIn(s.get("active"), ids, s["id"])

    def test_side_stacks_hold_the_listed_panels(self):
        # (mods in order, the mod that opens first); top before bottom, in each column
        expected = {
            "ob-left": [(["ob-sessions", "ob-search", "ob-bookmarks"], "ob-sessions"),
                        (["ob-agents", "ob-recent"], "ob-agents")],
            "ob-right": [(["ob-quotas", "ob-props", "files", "changes", "insights", "obsidian"], "ob-quotas"),
                         (["ob-graph", "ob-outline"], "ob-graph")],
        }
        for column, stacks_wanted in expected.items():
            col = find(self.layout, column)
            stacks = [n for n in walk(col) if n.get("type") == "stack"]
            self.assertEqual(len(stacks), 2, column)
            for stack, (mods, opens) in zip(stacks, stacks_wanted):
                got = [c["content"]["mod"] for c in stack["children"]]
                self.assertEqual(got, mods, stack["id"])
                active = next(c for c in stack["children"] if c["id"] == stack["active"])
                self.assertEqual(active["content"]["mod"], opens, stack["id"])

    def test_always_running_blocks_stay_visible_and_are_explicit(self):
        # Every 0 px block keeps a script instance and its timers alive for the whole session:
        #   ob-feed-scan: polls agent sessions, runs, subagents, and touches on a 1s tick (2s live, 15s idle, 60s retry).
        expected_ids = {"ob-feed-scan"}
        zero_px_blocks = [
            n for n in walk(self.layout)
            if n.get("type") == "block"
            and isinstance((n.get("size") or {}).get("px"), (int, float))
            and not isinstance((n.get("size") or {}).get("px"), bool)
            and (n.get("size") or {}).get("px") == 0
        ]
        hideable = hideable_ids()
        for b in zero_px_blocks:
            chain = ancestors(self.layout, b)
            self.assertIsNotNone(chain, b.get("id"))
            self.assertEqual(sorted(set(chain + [b["id"]]) & hideable), [], b.get("id"))
        self.assertEqual(
            {b["id"] for b in zero_px_blocks},
            expected_ids,
            "Each 0 px block keeps a script instance and its timers alive for the whole session, "
            "so each one must be added to this set on purpose with what it polls and how often.",
        )

    def test_status_row_only_mounts_status_and_feed_only_scans(self):
        self.assertEqual([c["id"] for c in find(self.layout, "ob-statusrow")["children"]], ["ob-status"])
        # Only the 0 px scanner copy of ob-feed remains mounted in vaultr.json.
        roles = [(n.get("content") or {}).get("props", {}).get("role") for n in walk(self.layout)
                 if (n.get("content") or {}).get("mod") == "ob-feed"]
        self.assertEqual(roles, ["scan"])

    def test_side_columns_divide_their_two_halves_alike(self):
        # The node holding a side column's two halves (top and bottom stacks) draws a divider, left and right alike,
        # and the draggable boundary between the halves has the same resizable/min on both sides.
        def halves_parent(col):
            for n in walk(col):
                kids = n.get("children") or []
                if len(kids) == 2 and all(any(x.get("type") == "stack" for x in walk(k)) for k in kids):
                    return n
            self.fail(f"{col['id']} has no node holding its two halves")

        seen = {}
        for column in ("ob-left", "ob-right"):
            parent = halves_parent(find(self.layout, column))
            self.assertTrue(parent.get("divider"), f"{parent['id']} (in {column}) has no divider")
            top, bottom = parent["children"]
            seen[column] = [(k.get("resizable", True), k.get("min")) for k in (top, bottom)]
        self.assertEqual(seen["ob-left"], seen["ob-right"])

    @unittest.skipUnless(NODE, "node is not installed")
    def test_view_tables_agree_with_the_layout(self):
        tables = run_kit("return { views: K.VIEWS, node: K.NODE };")
        stack_children = {
            c["id"]
            for n in walk(self.layout) if n.get("type") == "stack"
            for c in (n.get("children") or [])
        }
        view_keys = set(tables["views"])
        self.assertEqual(sorted(stack_children - view_keys), [], "stack children missing from VIEWS")
        self.assertEqual(sorted(view_keys - stack_children), [], "VIEWS keys not in any layout stack")
        layout_ids = {n["id"] for n in walk(self.layout) if "id" in n}
        bad_nodes = {k: v for k, v in tables["node"].items() if v not in layout_ids}
        self.assertEqual(bad_nodes, {}, "NODE values missing from layout")
        self.assertTrue(hideable_ids().issubset(layout_ids))

    @unittest.skipUnless(NODE, "node is not installed")
    def test_views_resolve_wherever_they_sit(self):
        """A view is found by its id, never by its position."""
        rearranged = copy.deepcopy(self.layout)
        stacks = [n for n in walk(rearranged) if n.get("type") == "stack"]
        orig_children = [list(s["children"]) for s in stacks]
        orig_stack = {c["id"]: s["id"] for s in stacks for c in s["children"]}
        moved_stack = {}
        for i, s in enumerate(stacks):
            s["children"] = list(reversed(orig_children[(i - 1) % len(stacks)]))
            s["active"] = s["children"][0]["id"]
            for c in s["children"]:
                moved_stack[c["id"]] = s["id"]

        res = run_kit(
            f"const shipped = {json.dumps(self.layout)};\n"
            f"const moved = {json.dumps(rearranged)};\n"
            "const out = {};\n"
            "for (const id of Object.keys(K.VIEWS)) {\n"
            "  const node = K.findNode(moved, id);\n"
            "  const stack = K.stackOf(moved, id);\n"
            "  const origNode = K.findNode(shipped, id);\n"
            "  out[id] = {\n"
            "    foundId: node?.id ?? null,\n"
            "    stackId: stack?.id ?? null,\n"
            "    info: K.viewInfo(node),\n"
            "    shippedInfo: K.viewInfo(origNode),\n"
            "    shown: K.isShown(moved, id),\n"
            "  };\n"
            "}\n"
            "return out;",
            layout_tree=rearranged,
        )
        self.assertEqual(set(res), set(orig_stack))
        for vid, got in res.items():
            with self.subTest(view=vid):
                self.assertEqual(got["foundId"], vid)
                self.assertEqual(got["stackId"], moved_stack[vid])
                self.assertNotEqual(got["stackId"], orig_stack[vid])
                self.assertEqual(got["info"], got["shippedInfo"])
        for s in stacks:
            self.assertTrue(res[s["active"]]["shown"], s["active"])
            for other in s["children"][1:]:
                self.assertFalse(res[other["id"]]["shown"], other["id"])


if __name__ == "__main__":
    unittest.main()
