"""The Hotkeys tab on another platform, below the UI.

The end-to-end suite (test/e2e) runs on whatever machine has a driver, which is not a Mac. These tests run the real
Hotkeys tab code (mods/ob-settings/hotkeys.js with the real kit.js, keysfile.js and registry) under node, with the
app's modules replaced by stubs that report the platform, and press keys through the same handler the app calls.
They check the platform key from end to end: what a press is captured as, what the row and the warnings call it,
what is written to keys.json, and that a conflict is found whichever word the file uses for it.
"""
import home_guard  # noqa: F401  (first: every test on a throwaway home)

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(home_guard.ROOT)
MOD = ROOT / "mods" / "ob-settings"
NODE = shutil.which("node")
HOST = {"herdr": "herdr-stub.mjs", "gpui-kit": "gpui-kit-stub.mjs", "gpui-base": "gpui-base-stub.mjs"}

# Every name a stubbed module exports is a "do nothing" element/function, unless it is given a body here.
PROXY = """
const proxyEl = () => {
  const p = new Proxy(function () {}, {
    get(_t, prop) {
      if (prop === "when") return (cond, fn) => { if (cond) fn(p); return p; };
      if (prop === Symbol.toPrimitive) return () => "";
      if (prop === "then") return undefined;
      return p;
    },
    apply() { return p; },
    construct() { return p; },
  });
  return p;
};
"""
HERDR = """
export const state = { platform: "linux", files: {}, keys: [], commands: [], shared: {}, closed: [], home: "/app" };
export const keys = () => state.keys;
export const commands = () => state.commands;
export const appHome = () => state.home;
export const readTextFile = async (path) => { if (!(path in state.files)) throw new Error("no such file"); return state.files[path]; };
export const writeTextFile = async (path, text, expect) => {
  if (expect != null && state.files[path] !== expect) throw new Error("changed");
  state.files[path] = text;
  state.keys = keysOf(text);
};
export const shared = (k) => state.shared[k];
export const setShared = (k, v) => { state.shared[k] = v; };
export const settings = () => ({ zoom: 1 });
export const window = () => ({ platform: state.platform, buttons: false });
export const props = () => ({ overlay: "ov" });
export const closeOverlay = (id) => { state.closed.push(id); };
export const nextCommand = () => new Promise(() => {});
// What the app's keys() would report for a keys.json text.
export function keysOf(text) {
  const out = [];
  for (const [section, body] of Object.entries(JSON.parse(text))) {
    for (const [chord, action] of Object.entries(body)) out.push({ section, keys: chord, action: typeof action === "string" ? action : JSON.stringify(action) });
  }
  return out;
}
"""
RUN = """
import { state, keysOf } from "./herdr-stub.mjs";
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
const input = JSON.parse(process.argv[2]);
state.platform = input.platform;
state.files["/app/keys.json"] = input.keys;
state.keys = keysOf(input.keys);
state.commands = [{ name: "tab.close", args: [] }, { name: "pane.close", args: [] }, { name: "tab.new", args: [] }];
const hotkeys = await import("./hotkeys.js");
const pending = [];
const cx = {
  focus_handle: () => ({ focus() {} }),
  spawn: (fn) => { pending.push(Promise.resolve().then(() => fn(cx))); },
  timer: { after: () => {}, every: () => ({ cancel() {} }) },
  sleep: async () => {},
  notify: () => {},
  stop_propagation: () => {},
  bind_keys: () => {},
};
const settle = async () => { while (pending.length) await pending.shift(); };
const host = { state: {}, dismiss: () => state.closed.push("dialog") };
hotkeys.init(host, cx);
await settle();
const h = host.state.hotkeys;
const out = [];
for (const step of input.steps) {
  if (step.scope) h.command("scope", step.scope, cx);
  if (step.capture) h.command("capture", step.capture, cx);
  if (step.event) h.onKey(step.event, cx);                 // the handler the app calls for a key press
  if (step.mods) h.liveMods = step.mods;                   // what on_modifiers_changed stores
  if (step.command) h.command(step.command[0], step.command[1] ?? "", cx);
  await settle();
  const snap = h.snapshot(step.row ?? step.capture ?? null);
  out.push({ file: state.files["/app/keys.json"], capture: snap.capture, pending: snap.pending, banner: snap.banner, footer: snap.footer,
    row: snap.row, chip: h.capture ? h.captureChipText() : null });
}
console.log(JSON.stringify(out));
"""


def _stub_names(sources, module):
    names = set()
    for src in sources:
        for m in re.finditer(r'import\s*\{([^}]*)\}\s*from\s*"' + re.escape(module) + '"', src):
            for part in m.group(1).split(","):
                name = part.strip().split(" as ")[0].strip()
                if name:
                    names.add(name)
    return names


def run_hotkeys(platform, keys, steps):
    """Run the Hotkeys tab under node on `platform` from a keys.json text; one result per step."""
    with tempfile.TemporaryDirectory(dir=home_guard.TMP) as tmp:
        sources = {}
        for path in MOD.glob("*.js"):
            sources[path.name] = path.read_text(encoding="utf-8")
        for name, src in sources.items():
            for module, stub in HOST.items():
                src = src.replace(f'from "{module}"', f'from "./{stub}"')
            Path(tmp, name).write_text(src, encoding="utf-8")
        own = re.findall(r"^export (?:const|function|async function) (\w+)", HERDR, re.M)
        for module, stub in HOST.items():
            names = _stub_names(sources.values(), module)
            body = PROXY + (HERDR if module == "herdr" else "")
            for name in sorted(names - (set(own) if module == "herdr" else set())):
                body += f"export const {name} = proxyEl();\n"
            Path(tmp, stub).write_text(body, encoding="utf-8")
        Path(tmp, "run.mjs").write_text(RUN, encoding="utf-8")
        res = subprocess.run([NODE, str(Path(tmp, "run.mjs")), json.dumps({"platform": platform, "keys": keys, "steps": steps})],
                             capture_output=True, text=True, timeout=60)
        if res.returncode != 0:
            raise AssertionError(res.stderr[-3000:])
        return json.loads(res.stdout.strip().splitlines()[-1])


def press(key, **mods):
    """The key event the app hands a mod: `keystroke` spells the platform key "cmd" on every platform."""
    words = [w for w, on in (("ctrl", mods.get("control")), ("alt", mods.get("alt")), ("shift", mods.get("shift")), ("cmd", mods.get("platform"))) if on]
    full = {"control": False, "alt": False, "shift": False, "platform": False, "function": False, **mods}
    return {"key": key, "keystroke": "-".join(words + [key]), "modifiers": full}


MAC_KEYS = json.dumps({
    "global": {"cmd-w": "tab.close", "cmd-shift-w": "pane.close", "cmd-t": "tab.new"},
    "layout:vaultr": {"cmd-p": "mod.open:ob-switcher", "cmd-b": "layout.toggle:ob-left"},
}, indent=2) + "\n"
LINUX_KEYS = MAC_KEYS.replace("cmd-", "ctrl-")
LAYOUT = "layout:vaultr"
LEFT = "layout.toggle:ob-left"
RIGHT = "layout.toggle:ob-right"
SWITCHER = "mod.open:ob-switcher"


def section(text, name):
    return list(json.loads(text).get(name, {}).items())


@unittest.skipUnless(NODE, "node is not installed")
class PlatformKeyOnMacOS(unittest.TestCase):
    maxDiff = None

    def test_capture_writes_cmd_and_shows_the_command_symbol(self):
        """⌘+Y pressed for a row: keys.json gets "cmd-y", the row and the footer show ⌘, never Super."""
        (res,) = run_hotkeys("macos", MAC_KEYS, [{"capture": RIGHT, "event": press("y", platform=True), "row": RIGHT}])
        self.assertIn(("cmd-y", RIGHT), section(res["file"], LAYOUT))
        self.assertEqual([(c["chord"], c["label"]) for c in res["row"]["chips"]], [("cmd-y", "⌘ + Y")])
        self.assertEqual(res["footer"], "Saved: ⌘ + Y → Toggle right sidebar · Vaultr layout")
        self.assertNotIn("Super", json.dumps(res, ensure_ascii=False))
        self.assertNotIn("super", res["file"])

    def test_capture_chip_names_the_held_modifiers(self):
        """While a row waits and ⌘ and ⇧ are held, the chip reads "⇧ + ⌘ + …"."""
        (res,) = run_hotkeys("macos", MAC_KEYS, [{"capture": RIGHT, "mods": {"control": False, "alt": False, "shift": True, "platform": True}}])
        self.assertEqual(res["chip"], "⇧ + ⌘ + …")

    def test_warning_for_a_key_without_a_strong_modifier(self):
        """A plain letter is refused with the macOS names of the modifiers to hold."""
        (res,) = run_hotkeys("macos", MAC_KEYS, [{"capture": RIGHT, "event": press("y")}])
        self.assertEqual(res["banner"], {"level": "warn", "text": "Y alone would stop typing it in terminals. Hold ⌃, ⌥ or ⌘ with it."})
        self.assertEqual(res["capture"], RIGHT)
        self.assertEqual(res["file"], MAC_KEYS)

    def test_conflict_with_a_cmd_key_in_the_same_scope(self):
        """⌘+B for another row: the prompt names the command that has it, and nothing is written until Reassign."""
        asked, done = run_hotkeys("macos", MAC_KEYS, [
            {"capture": SWITCHER, "event": press("b", platform=True), "row": SWITCHER},
            {"command": ["reassign"], "row": SWITCHER},
        ])
        self.assertEqual(asked["pending"], {"action": SWITCHER, "chord": "cmd-b", "others": [LEFT]})
        self.assertEqual(asked["file"], MAC_KEYS)
        self.assertEqual(asked["row"]["warns"][0]["text"], "⌘ + B is already Toggle left sidebar in the Vaultr layout.")
        self.assertEqual(section(done["file"], LAYOUT), [("cmd-p", SWITCHER), ("cmd-b", SWITCHER)])
        self.assertEqual(done["footer"], "Saved: ⌘ + B → Open quick switcher · Vaultr layout (taken from Toggle left sidebar)")

    def test_conflict_is_found_when_the_file_says_super(self):
        """A file that spells the platform key "super" (or "win") still conflicts with a ⌘ press."""
        for word in ("super", "win"):
            keys = MAC_KEYS.replace('"cmd-b"', f'"{word}-b"')
            (res,) = run_hotkeys("macos", keys, [{"capture": SWITCHER, "event": press("b", platform=True)}])
            self.assertEqual(res["pending"], {"action": SWITCHER, "chord": "cmd-b", "others": [LEFT]}, word)
            self.assertEqual(res["file"], keys)

    def test_inherited_cmd_key_can_be_turned_off_from_its_row(self):
        """The reported screen (Vaultr layout, Close tab with a dim ⌘W from All layouts): its x turns the key off here."""
        before, off, on = run_hotkeys("macos", MAC_KEYS, [
            {"row": "tab.close"},
            {"command": ["off", "tab.close@cmd-w"], "row": "tab.close"},
            {"command": ["on", "tab.close@cmd-w"], "row": "tab.close"},
        ])
        chip = before["row"]["chips"][0]
        self.assertEqual((chip["kind"], chip["from"], chip["label"], chip["removable"]), ("inherited", "global", "⌘ + W", True))
        self.assertEqual(section(off["file"], LAYOUT)[-1], ("cmd-w", "terminal"))
        self.assertEqual(section(off["file"], "global"), section(MAC_KEYS, "global"))
        self.assertEqual(off["footer"], "Turned off ⌘ + W (Close tab) in the Vaultr layout")
        self.assertEqual([(w["text"], w["button"]) for w in off["row"]["warns"]], [("⌘ + W (global) is turned off in the Vaultr layout", "Turn on")])
        self.assertEqual(on["file"], MAC_KEYS)

    def test_ctrl_is_shown_as_the_control_symbol(self):
        """⌃ is its own key on macOS: ⌃⌥Y is written "ctrl-alt-y" and shown with ⌃ and ⌥."""
        (res,) = run_hotkeys("macos", MAC_KEYS, [{"capture": RIGHT, "event": press("y", control=True, alt=True), "row": RIGHT}])
        self.assertIn(("ctrl-alt-y", RIGHT), section(res["file"], LAYOUT))
        self.assertEqual(res["row"]["chips"][0]["label"], "⌃ + ⌥ + Y")


@unittest.skipUnless(NODE, "node is not installed")
class PlatformKeyElsewhere(unittest.TestCase):
    """The same presses off macOS, so the two platforms are checked by the same code."""

    def test_platform_key_is_super_in_labels_and_cmd_in_the_file(self):
        (res,) = run_hotkeys("linux", LINUX_KEYS, [{"capture": RIGHT, "event": press("y", platform=True), "row": RIGHT}])
        self.assertIn(("cmd-y", RIGHT), section(res["file"], LAYOUT))
        self.assertEqual(res["row"]["chips"][0]["label"], "Super + Y")
        self.assertEqual(res["footer"], "Saved: Super + Y → Toggle right sidebar · Vaultr layout")

    def test_warning_names_ctrl_alt_and_super(self):
        (res,) = run_hotkeys("linux", LINUX_KEYS, [{"capture": RIGHT, "event": press("y")}])
        self.assertEqual(res["banner"]["text"], "Y alone would stop typing it in terminals. Hold Ctrl, Alt or Super with it.")

    def test_capture_chip_names_the_held_modifiers(self):
        (res,) = run_hotkeys("linux", LINUX_KEYS, [{"capture": RIGHT, "mods": {"control": True, "alt": False, "shift": False, "platform": True}}])
        self.assertEqual(res["chip"], "Ctrl + Super + …")


if __name__ == "__main__":
    unittest.main()
