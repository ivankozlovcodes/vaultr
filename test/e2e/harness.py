"""The end-to-end harness: one isolated app, driven through a driver command.

The driver is any program that can start a throwaway Herdr window with this repo installed, inject keys and mouse
events into it, and stop it again. Its command line comes from the environment:

    VAULTR_E2E_DRIVER      the command (split like a shell line); unset: every e2e test skips
    VAULTR_E2E_INSTANCE    the name passed as `--instance` (default: vaultr-e2e), so a window you drive by hand is
                           left alone
    VAULTR_E2E_START_ARGS  extra arguments for `start` (for example a flag that shows or hides the window)
    VAULTR_E2E_ARTIFACTS   where a failing test saves its evidence (default: a fresh temp folder, printed)

The contract (docs/develop.md, "End-to-end tests", has the same list):

    start --instance N --repo DIR --copy   install DIR into a new app home, open the window, print one JSON object:
                                           app_home (required), app_log, fake_home
    stop --instance N                      close the window and remove everything `start` made
    status --instance N                    print JSON: errors, error_files, and app_status with overlays, zoom, layout,
                                           space, tab, focused_pane
    do --instance N COMMAND [ARGS...]      run an app or mod command (`ob-settings.state`, `tab.new --folder /tmp`)
    ls --instance N                        print the app's spaces, tabs and terminals as JSON
    key --instance N COMBO                 press a chord: modifiers ctrl, alt, shift, super and one key, joined by +
    type --instance N TEXT                 type text
    click|rclick|move --instance N X Y     pointer events at window pixels
    drag --instance N X1 Y1 X2 Y2
    scroll --instance N X Y up|down TICKS
    shot --instance N FILE                 save the window as a PNG
    logs --instance N --lines COUNT        print the app's log (0: all of it); used when `start` gave no app_log
    hc --instance N ARGS...                the terminal core's command line inside the sandbox

Tests assert on facts: the keys.json text in app_home, what the mods log through their test hooks (`state`, `dump`,
`where`), `status`, the layout state file, `ls`. A screenshot is evidence saved when a test fails, never the assertion.
"""
import home_guard  # noqa: F401  (first: every test on a throwaway home)

import atexit
import difflib
import json
import os
import pwd
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = home_guard.ROOT
HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER_ENV = "VAULTR_E2E_DRIVER"
LAYOUT = "vaultr"
LAYOUT_SCOPE = "layout:vaultr"
SESSIONS_SCOPE = "mod:ob-sessions"


def driver_argv():
    raw = os.environ.get(DRIVER_ENV, "").strip()
    return shlex.split(raw) if raw else None


SKIP = None if driver_argv() else f"{DRIVER_ENV} is not set (docs/develop.md, End-to-end tests)"


def driver_env():
    """The environment for the driver: this process's, without what home_guard changed (the driver makes its own
    throwaway home, and must find the real programs)."""
    env = dict(os.environ)
    try:
        env["HOME"] = pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        env.pop("HOME", None)
    env.pop("HERDR_APP_HOME", None)
    env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if p and p != home_guard.BIN)
    return env


class DriverError(AssertionError):
    pass


# ---------------------------------------------------------------- chords
# keys.json spelling -> the driver's combo. The key part is an X keysym name.
_KEYSYM = {
    "escape": "Escape", "backspace": "BackSpace", "enter": "Return", "tab": "Tab", "space": "space", "delete": "Delete",
    "left": "Left", "right": "Right", "up": "Up", "down": "Down", "home": "Home", "end": "End", "insert": "Insert",
    "pageup": "Prior", "pagedown": "Next",
    "\\": "backslash", ",": "comma", ".": "period", "/": "slash", "-": "minus", "=": "equal", ";": "semicolon",
    "'": "apostrophe", "`": "grave", "[": "bracketleft", "]": "bracketright",
}
_MODS = {"ctrl": "ctrl", "alt": "alt", "shift": "shift", "cmd": "super", "super": "super", "win": "super"}


def combo(chord):
    """"ctrl-shift-s" -> "ctrl+shift+s"; "ctrl--" -> "ctrl+minus"; "f5" -> "F5"; "cmd-w" -> "super+w"."""
    s = str(chord)
    if s == "-":
        parts = ["-"]
    elif s.endswith("--"):
        parts = [p for p in s[:-2].split("-") if p] + ["-"]
    else:
        parts = s.split("-")
    key = parts[-1]
    mods = [_MODS[m.lower()] for m in parts[:-1]]
    low = key.lower()
    if low in _KEYSYM:
        name = _KEYSYM[low]
    elif re.fullmatch(r"f\d{1,2}", low):
        name = low.upper()
    else:
        name = key
    return "+".join(mods + [name])


# ---------------------------------------------------------------- keys.json as text
def pairs(text):
    """keys.json -> [(section, [(chord, action), ...]), ...] in file order, duplicates kept."""
    data = json.loads(text, object_pairs_hook=list)
    out = []
    for name, body in data:
        out.append((name, [(k, v if isinstance(v, str) else json.dumps(v, sort_keys=True)) for k, v in body] if isinstance(body, list) else body))
    return out


def section(text, name):
    """The effective bindings of one section (the last duplicate wins), as an ordered list of (chord, action)."""
    for sec, body in pairs(text):
        if sec == name:
            seen = {}
            for k, v in body:
                seen.pop(k, None)
                seen[k] = v
            return list(seen.items())
    return None


def line_diff(before, after):
    """(removed, added): the entry lines that differ, each without indent and trailing comma. An edit of one binding
    is exactly one line here, so a test can say "this line was added and nothing else changed"."""
    norm = lambda t: [ln.strip().rstrip(",") for ln in t.splitlines()]
    a, b = norm(before), norm(after)
    removed, added = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op in ("replace", "delete"):
            removed += a[i1:i2]
        if op in ("replace", "insert"):
            added += b[j1:j2]
    return removed, added


def entry(chord, action):
    """One binding as install.sh and the Hotkeys tab write it: `"ctrl-b": "tab.new"`."""
    return f"{json.dumps(chord, ensure_ascii=False)}: {json.dumps(action, ensure_ascii=False)}"


def fixture_keys():
    """The keys.json every test starts from: a few of Herdr's own keys (fixtures/base-keys.json: `global`, `terminal`)
    and Vaultr's shipped keys (keys/vaultr-keys.json), laid out as install.sh writes them."""
    with open(os.path.join(HERE, "fixtures", "base-keys.json"), encoding="utf-8") as f:
        data = json.load(f)
    with open(os.path.join(ROOT, "keys", "vaultr-keys.json"), encoding="utf-8") as f:
        data.update(json.load(f))
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------- the app
class App:
    """One running sandbox. Use `app()`: the suite shares one window and stops it when the run ends."""

    def __init__(self):
        self.argv = driver_argv()
        self.instance = os.environ.get("VAULTR_E2E_INSTANCE", "vaultr-e2e")
        self.env = driver_env()
        self.info = {}
        self.started = False
        self.artifacts = os.environ.get("VAULTR_E2E_ARTIFACTS") or tempfile.mkdtemp(prefix="vaultr-e2e-")
        self.space = None
        self.calls = 0

    # ------------------------------------------------------------ driver
    def run(self, verb, *args, check=True, timeout=120):
        self.calls += 1
        cmd = [*self.argv, verb, "--instance", self.instance, *[str(a) for a in args]]
        res = subprocess.run(cmd, capture_output=True, text=True, env=self.env, timeout=timeout)
        if check and res.returncode != 0:
            raise DriverError(f"driver {verb} {' '.join(map(str, args))} failed ({res.returncode}): {(res.stderr or res.stdout).strip()[:600]}")
        return res

    def json(self, verb, *args):
        out = self.run(verb, *args).stdout
        try:
            return json.loads(out[out.index("{"):])
        except ValueError as e:
            raise DriverError(f"driver {verb}: no JSON in {out[:300]!r}") from e

    def start(self):
        self.run("stop", check=False)
        extra = shlex.split(os.environ.get("VAULTR_E2E_START_ARGS", ""))
        self.info = self.json("start", "--repo", ROOT, "--copy", *extra)
        self.started = True
        if not self.info.get("app_home"):
            raise DriverError("driver start printed no app_home")
        self.wait(lambda: self.status().get("errors") == [], "the window to be up without errors", 30)
        self.fresh_space()
        return self

    def stop(self):
        if self.started:
            self.started = False
            self.run("stop", check=False)

    @property
    def home(self):
        return self.info["app_home"]

    @property
    def keys_path(self):
        return os.path.join(self.home, "keys.json")

    # ------------------------------------------------------------ waiting
    def wait(self, fn, what, timeout=10.0, every=0.1):
        """Poll fn() until it returns something truthy; that value is returned. Fails with `what` on timeout."""
        end = time.monotonic() + timeout
        last = None
        while True:
            try:
                last = fn()
            except DriverError:
                raise
            if last:
                return last
            if time.monotonic() >= end:
                raise AssertionError(f"timed out after {timeout:g}s waiting for {what} (last: {str(last)[:300]})")
            time.sleep(every)

    # ------------------------------------------------------------ facts
    def status(self):
        st = self.json("status")
        app = st.get("app_status") or {}
        return {"errors": st.get("errors") or [], "error_files": st.get("error_files") or [],
                "overlays": app.get("overlays") or [], "zoom": app.get("zoom"), "layout": app.get("layout"),
                "space": app.get("space"), "tab": app.get("tab"), "pane": app.get("focused_pane")}

    def overlays(self):
        return self.status()["overlays"]

    def ls(self):
        return self.json("ls")

    def tabs(self, space=None):
        """The tabs of a space (default: the suite's own), as `ls` lists them."""
        want = space or self.space
        for sp in self.ls().get("spaces") or []:
            if sp.get("id") == want:
                return sp.get("tabs") or []
        return []

    def hidden(self, node):
        """Whether a layout node is hidden now (the app keeps what a person toggled in layouts/.state/<layout>.json)."""
        try:
            with open(os.path.join(self.home, "layouts", ".state", f"{LAYOUT}.json"), encoding="utf-8") as f:
                return bool((json.load(f).get("nodes") or {}).get(node, {}).get("hidden"))
        except (OSError, ValueError):
            return False

    def shared(self, key):
        try:
            with open(os.path.join(self.home, "shared.json"), encoding="utf-8") as f:
                return json.load(f).get(key)
        except (OSError, ValueError):
            return None

    def read_keys(self):
        with open(self.keys_path, encoding="utf-8") as f:
            return f.read()

    def write_keys(self, text):
        tmp = self.keys_path + ".e2e"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, self.keys_path)

    def keys_error(self):
        try:
            with open(os.path.join(self.home, "keys.error"), encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            return ""

    # ------------------------------------------------------------ the log (what the mods' test hooks print)
    def log_text(self):
        path = self.info.get("app_log")
        if not path and self.info.get("state_dir"):
            cand = os.path.join(self.info["state_dir"], "app.log")
            if os.path.isfile(cand):
                path = cand
        if path and os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                return f.read()
        out = self.run("logs", "--lines", "0").stdout
        return out.split("\n=== *.error files ===", 1)[0]

    def log_mark(self):
        return len(self.log_text())

    def log_since(self, mark):
        return self.log_text()[mark:]

    def hook(self, command, prefix, timeout=5.0):
        """Run a mod's test-hook command and return what it logged after `prefix` (one line)."""
        mark = self.log_mark()
        self.do(command)

        def found():
            chunk = self.log_since(mark)
            cut = chunk.rfind("\n")
            if cut < 0:
                return None
            for ln in reversed(chunk[:cut].splitlines()):
                i = ln.find(prefix)
                if i >= 0:
                    return [ln[i + len(prefix):].strip()]
            return None
        return self.wait(found, f"`{command}` to log {prefix!r}", timeout, 0.05)[0]

    # ------------------------------------------------------------ input
    def do(self, command, *args):
        return self.run("do", command, *args)

    def key(self, chord):
        self.run("key", combo(chord))

    def type(self, text):
        self.run("type", text)

    def click(self, x, y):
        self.run("click", int(x), int(y))

    def move(self, x, y):
        self.run("move", int(x), int(y))

    def shot(self, path):
        self.run("shot", path, check=False)

    # ------------------------------------------------------------ where a control is (kit.js mark / locateCommand)
    def arm(self, mod):
        """Ask a mod to note where it draws its controls. Once per opening of the mod (an overlay starts fresh)."""
        self.do(f"{mod}.locate:on")
        time.sleep(0.12)  # the mod draws again with the pointer watchers on

    def where(self, mod, ident):
        """The box of a control a mod drew: {x, y, w, h} in window pixels, or None when it is not drawn now.
        The mod must be armed (arm()). The pointer is moved first: that is what makes the mod note its boxes."""
        self._nudge = 1 - getattr(self, "_nudge", 0)
        self.move(6 + self._nudge * 3, 6)
        raw = self.hook(f"{mod}.where:{ident}", f"{mod}: where {ident} ")
        return json.loads(raw)

    def click_id(self, mod, ident, timeout=5.0):
        box = self.wait(lambda: self.where(mod, ident), f"{mod} to draw {ident}", timeout, 0.1)
        self.click(box["x"] + box["w"] / 2, box["y"] + box["h"] / 2)
        return box

    # ------------------------------------------------------------ a known window
    def close_overlays(self):
        # Transient "toast" overlays auto-dismiss and do not respond to overlay.close.
        end = time.monotonic() + 8.0
        while time.monotonic() < end:
            ov = self.overlays()
            if not ov:
                return
            if any(o != "toast" for o in ov):
                self.do("overlay.close")
            time.sleep(0.15)
        raise AssertionError(f"overlays would not close: {self.overlays()}")

    def fresh_space(self):
        """Close whatever spaces the window came with and make the suite's own: one space, one terminal tab in /tmp."""
        for sp in self.ls().get("spaces") or []:
            self.do("space.close", "--id", sp["id"], "--confirmed", "true")
        made = self.run("do", "space.new", "--name", "e2e", "--folder", "/tmp").stdout
        self.space = json.loads(made[made.index("{"):])["space"]
        self.wait(lambda: len(self.tabs()) == 1, "the suite's space to have one tab")

    def focus_terminal(self):
        """Give the keyboard to the terminal of the suite's first tab."""
        tab = self.tabs()[0]
        self.do("tab.select", "--id", tab["id"])
        self.do("pane.focus", "--pane", tab["terminals"][0]["pane"])

    def reset(self, keys=None):
        """Back to the known state every test starts from: no overlay, both side columns shown, zoom 1, one tab,
        the fixture keys.json and no keys.error."""
        self.close_overlays()
        for node in ("ob-left", "ob-right"):
            if self.hidden(node):
                self.do("layout.toggle", "--id", node)
        if self.status()["zoom"] != 1.0:
            self.do("app.zoom_reset")
        tabs = self.tabs()
        for extra in tabs[1:]:
            self.do("tab.close", "--id", extra["id"])
        if not tabs:
            self.fresh_space()
        want = fixture_keys() if keys is None else keys
        if self.read_keys() != want:
            self.write_keys(want)
        self.wait(lambda: not self.keys_error(), "keys.error to clear", 5)
        self.focus_terminal()

    # ------------------------------------------------------------ evidence
    def evidence(self, name):
        base = os.path.join(self.artifacts, re.sub(r"[^\w.-]+", "_", name))
        self.shot(base + ".png")
        try:
            with open(base + ".keys.json", "w", encoding="utf-8") as f:
                f.write(self.read_keys())
            with open(base + ".log", "w", encoding="utf-8") as f:
                f.write(self.log_text()[-20000:])
            with open(base + ".status.json", "w", encoding="utf-8") as f:
                json.dump(self.json("status"), f, indent=1)
        except (OSError, AssertionError):
            pass
        return base


_APP = None


def app():
    """The suite's one window: started on first use, stopped when the run ends."""
    global _APP
    if _APP is None:
        _APP = App()
        atexit.register(_APP.stop)
        try:
            _APP.start()
        except BaseException:
            _APP.stop()
            _APP = None
            raise
    return _APP


# ---------------------------------------------------------------- what a key press did
class Effects:
    """What the app visibly did between two snapshots, as a set of names. The names a test uses:

    left / right      the left / right side column was hidden or shown (layout.toggle:ob-left / ob-right)
    switcher          the quick switcher or command palette opened (mod.open:ob-switcher, ob-tabs.switcher:commands)
    settings          Vaultr's settings dialog opened (mod.open:ob-settings, ob-tabs.settings:hotkeys)
    herdr-settings    Herdr's own settings opened (app.settings)
    tab+ / tab-       a tab was added / closed (tab.new, tab.close)
    pane+             a pane was added (pane.split:right, pane.split:down)
    zoom+ / zoom-     the zoom changed (app.zoom_in, app.zoom_out)
    overlay:<name>    any other overlay that opened
    """

    def __init__(self, application):
        self.app = application

    def snapshot(self):
        st = self.app.status()
        tabs = self.app.tabs()
        cur = next((t for t in tabs if t.get("id") == st["tab"]), None)
        return {"left": self.app.hidden("ob-left"), "right": self.app.hidden("ob-right"), "overlays": list(st["overlays"]),
                "zoom": st["zoom"], "tabs": len(tabs), "panes": sum(len(t.get("terminals") or []) for t in tabs),
                "errors": st["errors"], "tab": st["tab"], "cur_panes": len((cur or {}).get("terminals") or [])}

    @staticmethod
    def diff(a, b):
        out = set()
        for side in ("left", "right"):
            if a[side] != b[side]:
                out.add(side)
        for name in b["overlays"]:
            if name not in a["overlays"]:
                out.add({"ob-switcher": "switcher", "ob-settings": "settings", "settings": "herdr-settings"}.get(name, f"overlay:{name}"))
        if b["tabs"] > a["tabs"]:
            out.add("tab+")
        elif b["tabs"] < a["tabs"]:
            out.add("tab-")
        elif b["panes"] > a["panes"]:
            out.add("pane+")
        if (b["zoom"] or 0) > (a["zoom"] or 0):
            out.add("zoom+")
        elif (b["zoom"] or 0) < (a["zoom"] or 0):
            out.add("zoom-")
        return out

    def of(self, chord, settle=0.5):
        """Press a chord and return what it did. Waits `settle` seconds for the app to finish acting."""
        before = self.snapshot()
        self.app.key(chord)
        end = time.monotonic() + settle
        after = self.snapshot()
        while not self.diff(before, after) and time.monotonic() < end:
            time.sleep(0.08)
            after = self.snapshot()
        if self.diff(before, after):
            time.sleep(0.15)  # a second effect of the same press (there must be none) gets time to show
            after = self.snapshot()
        return self.diff(before, after)


# ---------------------------------------------------------------- the base test case
@unittest.skipIf(SKIP, SKIP)
class E2ECase(unittest.TestCase):
    """A test on the shared window. Each test starts from App.reset() and saves evidence when it fails."""

    maxDiff = None
    KEYS = None  # a subclass or a test may start from another keys.json text (None: the fixture)

    @classmethod
    def setUpClass(cls):
        cls.app = app()
        cls.fx = Effects(cls.app)

    def setUp(self):
        self.app.reset(self.KEYS)
        self.addCleanup(self._after)

    def _failed(self):
        outcome = getattr(self, "_outcome", None)
        result = getattr(outcome, "result", None)
        if result is not None:
            return any(t is self for t, _ in list(getattr(result, "failures", [])) + list(getattr(result, "errors", [])))
        return any(err for _t, err in getattr(outcome, "errors", []) or [])

    def _after(self):
        st = None
        try:
            st = self.app.status()
        finally:
            if self._failed() or (st and (st["errors"] or st["error_files"])):
                base = self.app.evidence(self.id())
                sys.stderr.write(f"\n[e2e] evidence for {self.id()}: {base}.*\n")
        self.assertEqual(st["errors"], [], "the app reports errors after this test")
        self.assertEqual(st["error_files"], [], "the app wrote error files during this test")

    # ------------------------------------------------------------ assertions
    def assertEffect(self, chord, want, msg=None):
        """Pressing `chord` does exactly `want` (a set of Effects names; empty: nothing visible)."""
        got = self.fx.of(chord)
        self.assertEqual(got, set(want), msg or f"pressing {chord} should do {sorted(want) or 'nothing'}")
        self.undo(got)

    def undo(self, effects):
        """Put back what a press did, so the next press starts from the same window."""
        if effects & {"switcher", "settings", "herdr-settings"} or any(e.startswith("overlay:") for e in effects):
            self.app.close_overlays()
        for side in ("left", "right"):
            if side in effects and self.app.hidden(f"ob-{side}"):
                self.app.do("layout.toggle", "--id", f"ob-{side}")
        if effects & {"zoom+", "zoom-"}:
            self.app.do("app.zoom_reset")
        if "tab+" in effects:
            for extra in self.app.tabs()[1:]:
                self.app.do("tab.close", "--id", extra["id"])
        if effects & {"tab+", "tab-", "pane+"}:
            if "pane+" in effects or "tab-" in effects:
                self.app.fresh_space()
            self.app.focus_terminal()

    def assertFileEdit(self, before, after, removed=(), added=(), msg=None):
        """keys.json changed by exactly these entry lines (see line_diff) and still parses."""
        json.loads(after)
        got_removed, got_added = line_diff(before, after)
        self.assertEqual((sorted(got_removed), sorted(got_added)), (sorted(removed), sorted(added)),
                         msg or "keys.json should change by exactly these lines")
