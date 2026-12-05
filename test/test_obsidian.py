"""mods/obsidian: the vault settings are merged and read by pure rules in mods/obsidian/config.js, run here through node.
The Notes panel must notice a change to obsidian.json without a reload: settingsStamp() tells it when the text changed.
A full path is `~/...` or absolute; a relative path is refused, because the mod resolves it against the process folder."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import json
import os
import shutil
import subprocess
import unittest
from node_stub import local_imports

ROOT = home_guard.ROOT
CONFIG = os.path.join(ROOT, "mods", "obsidian", "config.js")


def call(fn, *args):
    return call_in(CONFIG, fn, *args)


def call_in(path, fn, *args):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node is not installed")
    code = (f"import * as m from {json.dumps(path)};"
            "let s='';process.stdin.on('data',d=>s+=d);process.stdin.on('end',()=>{"
            "const a=JSON.parse(s);let r;try{r=m[a.fn](...a.args);}catch(e){r={threw:String(e.message)};}"
            "process.stdout.write(JSON.stringify(r===undefined?null:r));});")
    res = subprocess.run([node, "--input-type=module", "-e", code], input=json.dumps({"fn": fn, "args": list(args)}),
                         capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        raise AssertionError(f"node failed:\n{res.stderr}")
    return json.loads(res.stdout)


HOME = "/tmp/vaultr-home"  # a fixture home that does not look personal (test_repo checks tracked files)
DAILY_RULES = os.path.join(ROOT, "mods", "ob-tabs", "vault_rules.js")
OB_TABS = os.path.join(ROOT, "mods", "ob-tabs", "main.js")
PANEL = os.path.join(ROOT, "mods", "obsidian", "panel.js")
VAULT = os.path.join(ROOT, "mods", "obsidian", "vault.js")
LINKS = os.path.join(ROOT, "mods", "obsidian", "links.js")
LINK_ENTRY = os.path.join(ROOT, "mods", "obsidian", "link.js")


class ExpandPath(unittest.TestCase):
    def test_tilde_becomes_home(self):
        self.assertEqual(call("expandPath", "~/Notes", HOME), "/tmp/vaultr-home/Notes")
        self.assertEqual(call("expandPath", "~", HOME), "/tmp/vaultr-home")

    def test_absolute_kept_without_trailing_slash(self):
        self.assertEqual(call("expandPath", "/srv/vault/", HOME), "/srv/vault")

    def test_relative_is_refused(self):
        self.assertIsNone(call("expandPath", "Notes", HOME))
        self.assertIsNone(call("expandPath", "./Notes", HOME))


class BuildConfig(unittest.TestCase):
    """The value in effect: obsidian.json wins over the vault's daily-notes.json, which wins over the defaults."""
    def build(self, own, registered=None, daily=None, app=None):
        return call("buildConfig", {"own": own, "registered": registered, "daily": daily or {}, "app": app or {}, "home": HOME})

    def test_own_vault_and_daily_keys_win(self):
        c = self.build({"vault": "~/Notes", "dailyFolder": "Journal", "dailyFormat": "DD-MM"},
                       registered="/reg/vault", daily={"folder": "0 Inbox", "format": "YYYY", "template": "T/Day"})
        self.assertEqual(c["root"], "/tmp/vaultr-home/Notes")
        self.assertEqual(c["daily"], {"folder": "Journal", "format": "DD-MM", "template": "T/Day"})

    def test_unset_vault_has_no_fallback_even_when_obsidian_names_one(self):
        self.assertEqual(self.build({}, registered="/reg/vault/"), {"threw": "No vault set."})
        self.assertEqual(self.build({"vault": "   "}, registered="/reg/vault/"), {"threw": "No vault set."})

    def test_relative_own_vault_is_an_error_not_a_guess(self):
        self.assertIn("threw", self.build({"vault": "Notes"}, registered="/reg/vault"))

    def test_no_vault_at_all_is_an_error(self):
        self.assertEqual(self.build({}, registered=None), {"threw": "No vault set."})

    def test_set_vault_names_the_vault(self):
        self.assertEqual(self.build({"vault": "~/Notes"})["name"], "Notes")

    def test_editor_is_an_argument_list_only_when_set(self):
        self.assertEqual(self.build({"vault": "/v", "editor": ["code", "--wait"]})["editor"], ["code", "--wait"])
        self.assertIsNone(self.build({"vault": "/v"})["editor"])

    def test_link_target_defaults_to_obsidian_and_accepts_known_modes(self):
        self.assertEqual(self.build({"vault": "/v"})["linkTarget"], "obsidian")
        self.assertEqual(self.build({"vault": "/v", "linkTarget": "viewer"})["linkTarget"], "viewer")
        self.assertEqual(self.build({"vault": "/v", "linkTarget": " Editor "})["linkTarget"], "editor")
        self.assertEqual(self.build({"vault": "/v", "linkTarget": "unknown"})["linkTarget"], "obsidian")

    def test_remote_vaults_normalizes_and_filters_entries(self):
        c = self.build({
            "vault": "/v",
            "remoteVaults": [" /srv/remote/Notes/ ", "~/sync/vault\\", "relative/path", "/", "~", "", "/srv/remote/Notes"],
        })
        self.assertEqual(c["remoteVaults"], ["/srv/remote/Notes", "~/sync/vault"])
        self.assertEqual(self.build({"vault": "/v"})["remoteVaults"], [])


class SettingsStamp(unittest.TestCase):
    def test_same_text_same_stamp(self):
        self.assertEqual(call("settingsStamp", '{"a":1}', None), call("settingsStamp", '{"a":1}', None))

    def test_changed_obsidian_json_changes_the_stamp(self):
        self.assertNotEqual(call("settingsStamp", '{"vault":"/a"}', None), call("settingsStamp", '{"vault":"/b"}', None))

    def test_changed_daily_notes_changes_the_stamp(self):
        self.assertNotEqual(call("settingsStamp", None, '{"folder":"a"}'), call("settingsStamp", None, '{"folder":"b"}'))

    def test_missing_files_have_a_stamp_distinct_from_empty(self):
        self.assertNotEqual(call("settingsStamp", None, None), call("settingsStamp", "", None))


class PanelReloads(unittest.TestCase):
    """Weak: the Notes panel polls the settings stamp and re-watches a new root. Only the source shows it (no app here)."""
    def test_panel_polls_settings_and_rewatches_a_new_root(self):
        with open(os.path.join(ROOT, "mods", "obsidian", "panel.js"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("cx.timer.every(SETTINGS_EVERY, (cx) => this.checkSettings(cx))", src)
        self.assertIn("vault.stamp()", src)
        self.assertIn("c.root !== this.root", src)

    def test_a_failed_watch_polls_once_and_a_rewatch_stops_it(self):
        # Weak (source only): a failed watchFolder starts one 15 s reload poll. It used to start a new one per failure
        # and never stop any; the handle is kept, cancelled when the folder is watched again, and checks its gen.
        with open(PANEL, encoding="utf-8") as f:
            src = f.read()
        watch = src[src.index("  watch(root, cx) {"):src.index("  toggle(path) {")]
        self.assertIn("this.poll?.cancel()", watch)
        self.assertIn("this.poll = cx.timer.every(", watch)
        self.assertLess(watch.index("this.poll?.cancel()"), watch.index("cx.spawn("), "cancel before the new watch starts")


class DailyVault(unittest.TestCase):
    """ob-tabs keeps its own copy of the vault rule (mods cannot import each other). It must give the same answer."""
    def rule(self, own):
        return call_in(DAILY_RULES, "vaultFor", own, HOME)

    def test_unset_vault_is_not_guessed(self):
        r = self.rule({})
        self.assertTrue(r.get("unset"))
        self.assertIsNone(r.get("root"))
        self.assertEqual(r["error"], "Set your vault in Settings first.")

    def test_no_fallback_even_with_obsidian_registry_present(self):
        # vaultFor takes obsidian.json only: there is no registry argument to fall back on.
        self.assertTrue(self.rule({"vault": ""}).get("unset"))

    def test_relative_vault_is_refused(self):
        r = self.rule({"vault": "Notes"})
        self.assertIsNone(r.get("root"))
        self.assertIn("full path", r["error"])

    def test_tilde_and_absolute_vaults(self):
        self.assertEqual(self.rule({"vault": "~/Notes/"}), {"root": "/tmp/vaultr-home/Notes"})
        self.assertEqual(self.rule({"vault": "/srv/v"}), {"root": "/srv/v"})

    def test_same_expansion_as_the_obsidian_mod(self):
        for p in ["~/Notes", "~", "/srv/vault/", "Notes", "./x", "   ", "C:\\v\\", "\\\\server\\share\\"]:
            with self.subTest(path=p):
                self.assertEqual(call_in(DAILY_RULES, "expandPath", p, HOME), call("expandPath", p, HOME))


class WiringNoVault(unittest.TestCase):
    """Source checks: the daily command and the Notes panel use the no-fallback rule and show the empty state."""
    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def test_daily_command_says_set_your_vault_and_uses_the_rule(self):
        src = self.read(OB_TABS)
        self.assertIn("vaultFor", src)  # the rule, with its "Set your vault in Settings first" text, is in vault_rules.js
        self.assertIn("vault.error", src)  # and the command shows that message
        self.assertIn("Set your vault in Settings first", self.read(DAILY_RULES))
        self.assertNotIn("md.obsidian.Obsidian", src)  # the registry copy is gone from ob-tabs

    def test_obsidian_mod_does_not_read_obsidians_vault_list(self):
        src = self.read(VAULT)
        self.assertNotIn("registries", src)
        self.assertNotIn("Application Support", src)

    def test_notes_panel_shows_the_empty_state_with_the_settings_button(self):
        src = self.read(PANEL)
        self.assertIn("noVault", src)
        self.assertIn("No vault set.", src)
        self.assertIn("Set vault…", src)
        self.assertIn('run("ob-tabs.settings:vault")', src)

class VaultAbsPath(unittest.TestCase):
    def test_joins_unix_and_windows_roots_with_notes_and_folders(self):
        self.assertEqual(call("vaultAbsPath", "/srv/vault", "Projects/Plan.md"), "/srv/vault/Projects/Plan.md")
        self.assertEqual(call("vaultAbsPath", "/srv/vault/", "/Projects/Sub"), "/srv/vault/Projects/Sub")
        self.assertEqual(call("vaultAbsPath", "/", "Note.md"), "/Note.md")
        self.assertEqual(call("vaultAbsPath", "C:\\Vault\\", "Projects/Plan.md"), "C:\\Vault\\Projects\\Plan.md")

    def test_rejects_relative_root_empty_rel_or_control_chars(self):
        self.assertIsNone(call("vaultAbsPath", "Vault", "Note.md"))
        self.assertIsNone(call("vaultAbsPath", "/srv/vault", ""))
        self.assertIsNone(call("vaultAbsPath", None, "Note.md"))
        self.assertIsNone(call("vaultAbsPath", "/srv/vault", "bad\n.md"))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PanelDragPaths(unittest.TestCase):
    """Notes panel renders local drag_paths({ on: null }) on note and folder rows, not section headers."""

    def test_panel_renders_drag_paths_for_notes_and_folders_only(self):
        import tempfile
        from pathlib import Path
        node = shutil.which("node")
        with tempfile.TemporaryDirectory(prefix="obsidian-drag-") as folder:
            mod_dir = Path(folder)
            shutil.copy(CONFIG, mod_dir / "config.js")
            panel_src = Path(PANEL).read_text(encoding="utf-8")
            panel_src = local_imports(panel_src)
            (mod_dir / "panel.js").write_text(panel_src, encoding="utf-8")
            (mod_dir / "package.json").write_text('{"type":"module"}\n', encoding="utf-8")
            (mod_dir / "gpui-kit.js").write_text(
                "export const elements = new Map();\n"
                "export function makeEl() {\n"
                "  const rec = { id: null, drag: null, click: null };\n"
                "  const p = new Proxy(() => p, {\n"
                "    get(_t, prop) {\n"
                "      if (prop === '__rec') return rec;\n"
                "      if (prop === 'id') return (v) => { rec.id = v; elements.set(v, rec); return p; };\n"
                "      if (prop === 'when') return (c, fn) => { if (c) fn(p); return p; };\n"
                "      if (prop === 'drag_paths') return (paths, opts) => { rec.drag = { paths, opts }; return p; };\n"
                "      if (prop === 'on_click') return (fn) => { rec.click = fn; return p; };\n"
                "      return () => p;\n"
                "    },\n"
                "  });\n"
                "  return p;\n"
                "}\n"
                "export const div = () => makeEl();\n"
                "export const svg = () => makeEl();\n",
                encoding="utf-8",
            )
            (mod_dir / "gpui-base.js").write_text(
                'import { makeEl } from "./gpui-kit.js";\nexport const h_flex = () => makeEl(), v_flex = () => makeEl();\n',
                encoding="utf-8",
            )
            (mod_dir / "herdr.js").write_text(
                "export const nextCommand = () => new Promise(() => {});\n"
                "export const notify = () => {};\n"
                "export const run = () => {};\n"
                "export const theme = () => ({ chrome: '#111', border: '#222', hover: '#333', selected: '#444', foreground: '#fff', muted: '#aaa', dim: '#777', input: '#555', blocked: '#f00' });\n"
                "export const watchFolder = () => new Promise(() => {});\n",
                encoding="utf-8",
            )
            (mod_dir / "vault.js").write_text(
                "export const opened = [];\n"
                "export const config = async () => ({ root: '/srv/vault', name: 'Vault' });\n"
                "export const notes = async () => ['Projects/Plan.md', 'Inbox.md'];\n"
                "export const stamp = async () => 's1';\n"
                "export const title = (p) => p.split('/').pop().replace(/\\.md$/i, '');\n"
                "export const folderOf = (p) => (p.includes('/') ? p.slice(0, p.lastIndexOf('/')) : '');\n"
                "export const open = (p, how) => opened.push([p, how]);\n"
                "export const today = async () => 'Today.md';\n",
                encoding="utf-8",
            )
            code = (
                f'import {{ Panel }} from "{(mod_dir / "panel.js").as_uri()}";\n'
                f'import {{ elements }} from "{(mod_dir / "gpui-kit.js").as_uri()}";\n'
                f'import {{ opened }} from "{(mod_dir / "vault.js").as_uri()}";\n'
                "globalThis.localStorage = { getItem: () => null, setItem() {} };\n"
                "const tasks = [];\n"
                "const cx = { focus_handle: () => ({ focus() {}, is_focused: () => false }), spawn: (fn) => { tasks.push(fn(cx)); }, timer: { every: () => {}, after: () => {} }, notify: () => {} };\n"
                "const p = new Panel();\n"
                "p.init(cx);\n"
                "await tasks[0];\n"
                "p.open.add('Projects');\n"
                "p.render();\n"
                "elements.get('n:Projects/Plan.md').click({ modifiers: {} }, cx);\n"
                "console.log(JSON.stringify({\n"
                "  secRecent: elements.get('recent')?.drag ?? null,\n"
                "  secFiles: elements.get('files')?.drag ?? null,\n"
                "  recentNote: elements.get('r:Projects/Plan.md')?.drag ?? null,\n"
                "  folder: elements.get('f:Projects')?.drag ?? null,\n"
                "  treeNote: elements.get('n:Projects/Plan.md')?.drag ?? null,\n"
                "  rootNote: elements.get('n:Inbox.md')?.drag ?? null,\n"
                "  opened,\n"
                "}));\n"
            )
            res = subprocess.run([node, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            got = json.loads(res.stdout)
            self.assertIsNone(got["secRecent"])
            self.assertIsNone(got["secFiles"])
            self.assertEqual(got["recentNote"], {"paths": ["/srv/vault/Projects/Plan.md"], "opts": {"on": None}})
            self.assertEqual(got["folder"], {"paths": ["/srv/vault/Projects"], "opts": {"on": None}})
            self.assertEqual(got["treeNote"], {"paths": ["/srv/vault/Projects/Plan.md"], "opts": {"on": None}})
            self.assertEqual(got["rootNote"], {"paths": ["/srv/vault/Inbox.md"], "opts": {"on": None}})
            self.assertEqual(got["opened"], [["Projects/Plan.md", "viewer"]])


class TerminalLinks(unittest.TestCase):
    """Pure rules in mods/obsidian/links.js: mapping local, remote, file://, and relative .md links to vault notes."""

    CFG = {"root": "/srv/sync/My Drive/Notes", "name": "Notes", "remoteVaults": []}

    def candidates(self, click, cfg=None, opts=None):
        args = [click, cfg or self.CFG]
        if opts is not None:
            args.append(opts)
        return call_in(LINKS, "linkCandidates", *args)

    def test_parse_file_uri_decodes_spaces_authorities_windows_and_lines(self):
        self.assertEqual(
            call_in(LINKS, "parseFileUri", "file:///srv/sync/My%20Drive/Notes/wiki/guide.md#L42"),
            {"path": "/srv/sync/My Drive/Notes/wiki/guide.md", "line": 42},
        )
        self.assertEqual(
            call_in(LINKS, "parseFileUri", "file://localhost/srv/Notes/a.md#L10-L20"),
            {"path": "/srv/Notes/a.md", "line": 10},
        )
        self.assertEqual(
            call_in(LINKS, "parseFileUri", "file://remote-host/srv/box/Notes/a.md#Heading"),
            {"path": "/srv/box/Notes/a.md", "line": None},
        )
        self.assertEqual(
            call_in(LINKS, "parseFileUri", "file:///C:/Work/Notes/doc.md?x=1"),
            {"path": "C:/Work/Notes/doc.md", "line": None},
        )
        self.assertEqual(
            call_in(LINKS, "parseFileUri", "file:///srv/Notes/100%%20caf%C3%A9%20(v1)+a%23b%2520.md"),
            {"path": "/srv/Notes/100% café (v1)+a#b%20.md", "line": None},
        )
        self.assertIsNone(call_in(LINKS, "parseFileUri", "https://example.com/a.md"))

    def test_strip_line_suffix_handles_line_col_and_trailing_dot(self):
        self.assertEqual(call_in(LINKS, "stripLineSuffix", "wiki/guide.md:12:5."), {"path": "wiki/guide.md", "line": 12})
        self.assertEqual(call_in(LINKS, "stripLineSuffix", "C:/Notes/a.md:7"), {"path": "C:/Notes/a.md", "line": 7})
        self.assertEqual(call_in(LINKS, "stripLineSuffix", "wiki/guide.md"), {"path": "wiki/guide.md", "line": None})

    def test_local_vault_file_matches_and_local_repo_file_is_not_hijacked(self):
        self.assertEqual(
            self.candidates({"link": {"kind": "file", "raw": "file:///...", "path": "/srv/sync/My Drive/Notes/wiki/guide.md"}}),
            ["wiki/guide.md"],
        )
        # Existing local file outside the vault must pass through to the OS opener even if named like a note.
        self.assertEqual(
            self.candidates({"link": {"kind": "file", "raw": "./docs/develop.md", "path": "/srv/repo/docs/develop.md"}}),
            [],
        )
        self.assertEqual(
            self.candidates({"link": {"kind": "file", "raw": "/srv/repo/Notes/README.md", "path": "/srv/repo/Notes/README.md"}}),
            [],
        )

    def test_remote_file_uri_matches_by_vault_name_and_synthetic_root(self):
        self.assertEqual(
            self.candidates({
                "link": {"kind": "file", "raw": "file:///srv/box/Drive/My%20Drive/Notes/wiki/guide.md", "path": None},
                "source": {"machine": "box1"},
            }),
            ["wiki/guide.md"],
        )
        self.assertEqual(
            self.candidates({
                "link": {"kind": "file", "raw": "file:///Notes/wiki/guide.md", "path": None},
                "source": {"machine": "box2"},
            }),
            ["wiki/guide.md"],
        )

    def test_remote_vaults_matches_custom_folder_names_and_tilde_prefixes(self):
        cfg = {
            "root": "/srv/sync/Notes",
            "name": "Notes",
            "remoteVaults": ["/mnt/mirror", "/mnt/mirror/sub", "~/cache/vault-copy"],
        }
        self.assertEqual(
            self.candidates({"link": {"kind": "file", "raw": "file:///mnt/mirror/sub/daily/2026-01-01.md", "path": None}}, cfg),
            ["daily/2026-01-01.md", "sub/daily/2026-01-01.md"],
        )
        self.assertEqual(
            self.candidates({"link": {"kind": "file", "raw": "file:///srv/worker/cache/vault-copy/projects/a.md", "path": None}}, cfg),
            ["projects/a.md"],
        )
        # Local symlink alias listed in remoteVaults matches only under the local home, never unrelated subdirs.
        self.assertEqual(
            self.candidates(
                {"link": {"kind": "file", "raw": "~/cache/vault-copy/a.md", "path": "/tmp/vaultr-home/cache/vault-copy/a.md"}},
                cfg,
                {"home": HOME},
            ),
            ["a.md"],
        )
        self.assertEqual(
            self.candidates(
                {"link": {"kind": "file", "raw": "./README.md", "path": "/tmp/vaultr-home/git/app/cache/vault-copy/README.md"}},
                cfg,
                {"home": HOME},
            ),
            [],
        )

    def test_relative_paths_try_vault_cwd_first_and_block_traversal(self):
        self.assertEqual(
            self.candidates({
                "link": {"kind": "file", "raw": "./spec.md:15", "path": None},
                "source": {"machine": "box1", "cwd": "/srv/box/Notes/projects/alpha"},
            }),
            ["projects/alpha/spec.md", "spec.md"],
        )
        self.assertEqual(
            self.candidates({
                "link": {"kind": "file", "raw": "../beta/spec.md", "path": None},
                "source": {"machine": "box1", "cwd": "/srv/box/Notes/projects/alpha"},
            }),
            ["projects/beta/spec.md"],
        )
        # Traversal above vault root is rejected (both in link path and in source.cwd).
        self.assertEqual(
            self.candidates({
                "link": {"kind": "file", "raw": "../../outside.md", "path": None},
                "source": {"cwd": "/srv/sync/My Drive/Notes/sub"},
            }),
            [],
        )
        self.assertEqual(
            self.candidates({
                "link": {"kind": "file", "raw": "secret.md", "path": None},
                "source": {"cwd": "/srv/sync/My Drive/Notes/../other"},
            }),
            ["secret.md"],
        )
        for bad in [
            "file:///srv/box/Notes/%2e%2e/secret.md",
            "file:///srv/box/Notes/a%5c..%5c..%5csecret.md",
            "file:///srv/box/Notes/sub%2f..%2f..%2fsecret.md",
            "file:///srv/box/Notes/bad%00.md",
        ]:
            with self.subTest(bad=bad):
                self.assertEqual(self.candidates({"link": {"kind": "file", "raw": bad, "path": None}}), [])
        # Vault-relative path from an unrelated code repo cwd.
        self.assertEqual(
            self.candidates({
                "link": {"kind": "file", "raw": "wiki/guide.md", "path": None},
                "source": {"cwd": "/srv/code/app"},
            }),
            ["wiki/guide.md"],
        )

    def test_windows_drive_macos_case_canvas_and_unsupported_rejection(self):
        win_cfg = {"root": "C:\\Work\\Notes", "name": "Notes", "remoteVaults": []}
        self.assertEqual(
            self.candidates({"link": {"kind": "file", "raw": "file:///c:/work/notes/Sub/A.md", "path": "c:/work/notes/Sub/A.md"}}, win_cfg),
            ["Sub/A.md"],
        )
        # macOS case-insensitive local vault match works when opted in; POSIX stays case-sensitive otherwise.
        ci_click = {"link": {"kind": "file", "raw": "file:///...", "path": "/srv/sync/my drive/notes/wiki/guide.md"}}
        self.assertEqual(self.candidates(ci_click, self.CFG, {"caseInsensitive": True}), ["wiki/guide.md"])
        self.assertEqual(self.candidates(ci_click, self.CFG, {"caseInsensitive": False}), [])
        self.assertEqual(
            self.candidates({"link": {"kind": "file", "raw": "file:///srv/box/Notes/maps/overview%20v2.canvas", "path": None}}),
            ["maps/overview v2.canvas"],
        )
        self.assertEqual(self.candidates({"link": {"kind": "url", "raw": "https://example.com/a.md"}}), [])
        self.assertEqual(self.candidates({"link": {"kind": "file", "raw": "images/pic.png", "path": None}}), [])

    def test_link_line_prefers_explicit_line_then_uri_and_suffix(self):
        self.assertEqual(call_in(LINKS, "linkLine", {"link": {"line": 9, "raw": "a.md:4"}}), 9)
        self.assertEqual(call_in(LINKS, "linkLine", {"link": {"raw": "file:///Notes/a.md#L27"}}), 27)
        self.assertEqual(call_in(LINKS, "linkLine", {"link": {"raw": "wiki/a.md:14:2"}}), 14)
        self.assertIsNone(call_in(LINKS, "linkLine", {"link": {"raw": "wiki/a.md"}}))

    def test_mod_manifest_link_handler_pattern_matches_md_and_canvas_only(self):
        import re
        with open(os.path.join(ROOT, "mods", "obsidian", "mod.json"), encoding="utf-8") as f:
            rules = json.load(f)["link_handlers"]
        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0]["kind"], "file")
        pat = re.compile(rules[0]["pattern"])
        for ok in ("wiki/a.md", "README.MD", "maps/flow.canvas", "maps/FLOW.CANVAS"):
            self.assertRegex(ok, pat)
        for bad in ("wiki/a.mdx", "wiki/a.md.bak", "img/pic.png", "wiki/canvas"):
            self.assertNotRegex(bad, pat)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class HandleLink(unittest.TestCase):
    """End-to-end tests of mods/obsidian/link.js handleLink(click) under node."""

    def test_handle_link_opens_existing_vault_notes_and_passes_missing_or_unset(self):
        import tempfile
        from pathlib import Path
        node = shutil.which("node")
        with tempfile.TemporaryDirectory(prefix="obsidian-link-") as folder:
            mod_dir = Path(folder)
            shutil.copy(CONFIG, mod_dir / "config.js")
            shutil.copy(LINKS, mod_dir / "links.js")
            (mod_dir / "link.js").write_text(local_imports(Path(LINK_ENTRY).read_text(encoding="utf-8")), encoding="utf-8")
            (mod_dir / "package.json").write_text('{"type":"module"}\n', encoding="utf-8")
            (mod_dir / "herdr.js").write_text(
                "export const existing = new Set([\n"
                "  '/srv/Notes/wiki/guide.md',\n"
                "  '/srv/Notes/projects/alpha/spec.md',\n"
                "  '/srv/Notes/maps/flow.canvas',\n"
                "]);\n"
                "export const home = () => '/tmp/vaultr-home';\n"
                "export const window = () => ({ platform: 'macos' });\n"
                "export const readTextFile = async (p) => (existing.has(p) ? '# note' : null);\n",
                encoding="utf-8",
            )
            (mod_dir / "vault.js").write_text(
                "export const opened = [];\n"
                "export let currentCfg = { root: '/srv/Notes', name: 'Notes', linkTarget: 'obsidian', remoteVaults: [] };\n"
                "export let failOpen = false;\n"
                "export const setCfg = (c) => { currentCfg = c; };\n"
                "export const setFailOpen = (v) => { failOpen = v; };\n"
                "export const config = async () => { if (!currentCfg) throw new Error('No vault set.'); return currentCfg; };\n"
                "export const open = async (rel, how, line) => { if (failOpen) throw new Error('boom'); opened.push({ rel, how, line }); };\n",
                encoding="utf-8",
            )
            code = (
                f'import {{ handleLink }} from "{(mod_dir / "link.js").as_uri()}";\n'
                f'import {{ opened, setCfg, setFailOpen }} from "{(mod_dir / "vault.js").as_uri()}";\n'
                "const r1 = await handleLink({\n"
                "  link: { kind: 'file', raw: 'file:///srv/box/Notes/wiki/guide.md#L12', path: null },\n"
                "  source: { machine: 'remote1', cwd: '/srv/box/repo' },\n"
                "});\n"
                "setCfg({ root: '/srv/Notes', name: 'Notes', linkTarget: 'viewer', remoteVaults: [] });\n"
                "const r2 = await handleLink({\n"
                "  link: { kind: 'file', raw: 'spec.md:8', path: null, line: 8 },\n"
                "  source: { machine: 'remote1', cwd: '/srv/box/Notes/projects/alpha' },\n"
                "});\n"
                "const rCanvas = await handleLink({\n"
                "  link: { kind: 'file', raw: 'file:///srv/box/Notes/maps/flow.canvas', path: null },\n"
                "  source: { machine: 'remote1' },\n"
                "});\n"
                "const r3 = await handleLink({\n"
                "  link: { kind: 'file', raw: 'file:///srv/box/Notes/missing.md', path: null },\n"
                "  source: { machine: 'remote1' },\n"
                "});\n"
                "const r4 = await handleLink({\n"
                "  link: { kind: 'file', raw: './docs/develop.md', path: '/srv/repo/docs/develop.md' },\n"
                "  source: { machine: null, cwd: '/srv/repo' },\n"
                "});\n"
                "setFailOpen(true);\n"
                "const rFail = await handleLink({\n"
                "  link: { kind: 'file', raw: 'wiki/guide.md', path: null },\n"
                "  source: {},\n"
                "});\n"
                "setFailOpen(false);\n"
                "setCfg(null);\n"
                "const r5 = await handleLink({\n"
                "  link: { kind: 'file', raw: 'wiki/guide.md', path: null },\n"
                "  source: {},\n"
                "});\n"
                "console.log(JSON.stringify({ results: [r1, r2, rCanvas, r3, r4, rFail, r5], opened }));\n"
            )
            res = subprocess.run([node, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            got = json.loads(res.stdout)
            self.assertEqual(got["results"], ["handled", "handled", "handled", "pass", "pass", "pass", "pass"])
            self.assertEqual(got["opened"], [
                {"rel": "wiki/guide.md", "how": "obsidian", "line": 12},
                {"rel": "projects/alpha/spec.md", "how": "viewer", "line": 8},
                {"rel": "maps/flow.canvas", "how": "obsidian", "line": None},
            ])
