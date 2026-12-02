"""The Hotkeys tab of Vaultr's settings dialog, as a person uses it: clicks on its controls, real key presses.

Controls are found by the ids the tab gives them (`hk-add-<action>`, `hk-c-<action>-<i>-x`, ...) through the mod's
`where:<id>` test hook; what the tab shows is read through its `state` hook; what the app really uses through `dump`.
"""
import json
import time

from .harness import E2ECase, LAYOUT_SCOPE, SESSIONS_SCOPE, section

MOD = "ob-settings"
# The one binding the app always holds and no keys.json can change (its escape hatch).
BUILT_IN = ("ctrl-alt-shift-escape", "app.reset")
# The scope picker lists these four first, in this order (hotkeys.js FIXED_SCOPES).
SCOPES = [LAYOUT_SCOPE, "global", "terminal", SESSIONS_SCOPE]

# Commands the scenarios use, with where the fixture binds them.
LEFT = "layout.toggle:ob-left"         # ctrl-b in the Vaultr layout
RIGHT = "layout.toggle:ob-right"       # ctrl-shift-b in the Vaultr layout
SWITCHER = "mod.open:ob-switcher"      # ctrl-p in the Vaultr layout
PALETTE = "ob-tabs.switcher:commands"  # ctrl-shift-p in the Vaultr layout
SPLIT_RIGHT = "pane.split:right"       # ctrl-\ in the Vaultr layout, ctrl-shift-o in All layouts
SPLIT_DOWN = "pane.split:down"         # ctrl-shift-\ and ctrl-| in the Vaultr layout, ctrl-shift-e in All layouts
NEW_TAB = "tab.new"                    # ctrl-shift-t in All layouts (a Herdr key)
CLOSE_TAB = "tab.close"                # ctrl-shift-w in All layouts (a Herdr key)
ZOOM_IN = "app.zoom_in"                # ctrl-+ and ctrl-= in All layouts (Herdr keys)
UNBOUND = "ob-tabs.new"                # a Vaultr command with no key
OFF = "terminal"                       # the action of a key that is turned off: the program gets the key


class Hotkeys:
    def __init__(self, app):
        self.app = app

    # ------------------------------------------------------------ open and close
    def open(self):
        """Open Settings on the Hotkeys tab (as the `Open hotkeys` command does) with an empty filter."""
        self.app.do("ob-tabs.settings:hotkeys")
        self.app.wait(lambda: MOD in self.app.overlays(), "the settings dialog to open")
        self.app.wait(lambda: self.state().get("editable"), "the Hotkeys tab to load keys.json")
        if self.state()["filter"]:
            self.app.do(f"{MOD}.filter:")
        self.app.arm(MOD)
        self.wait_applied()
        return self

    def is_open(self):
        return MOD in self.app.overlays()

    def close(self):
        """Close the dialog with its x button."""
        self.click("st-close")
        self.app.wait(lambda: not self.is_open(), "the settings dialog to close")

    # ------------------------------------------------------------ facts
    def state(self, action=None):
        raw = self.app.hook(f"{MOD}.state:{action}" if action else f"{MOD}.state", f"{MOD}: state ")
        return json.loads(raw)

    def row(self, action):
        st = self.state(action)
        if st["row"] is None:
            raise AssertionError(f"the Hotkeys list does not show {action} (scope {st['scope']}, filter {st['filter']!r}, {st['assigned']})")
        return st["row"]

    def chips(self, action, kind=None):
        return [c for c in self.row(action)["chips"] if kind is None or c["kind"] == kind]

    def chords(self, action, kind="own"):
        return [c["chord"] for c in self.chips(action, kind)]

    def live(self):
        """What the app itself uses now: {section: {chord: action}} from keys()."""
        raw = self.app.hook(f"{MOD}.dump:*", f"{MOD}: keys() *: ")
        out = {sec: dict(r for r in rows if tuple(r) != BUILT_IN) for sec, rows in json.loads(raw).items()}
        return {sec: rows for sec, rows in out.items() if rows}

    def wait_applied(self, timeout=8.0):
        """Wait until the app has loaded the keys.json that is on disk now (every section, every binding)."""
        text = self.app.read_keys()
        want = {name: dict(body) for name, body in [(n, section(text, n)) for n in json.loads(text)] if body}

        def same():
            got = self.live()
            return got == want or None
        try:
            self.app.wait(same, "the app to load keys.json", timeout, 0.15)
        except AssertionError:
            got = self.live()
            diff = {s: sorted(set(want.get(s, {}).items()) ^ set(got.get(s, {}).items())) for s in set(want) | set(got)}
            raise AssertionError(f"the app did not load keys.json as written; differing bindings: { {s: d for s, d in diff.items() if d} }")
        return want

    def wait_idle(self, timeout=8.0):
        """Wait for a save to finish (the footer stops saying Saving…) and for the app to load the result."""
        time.sleep(0.1)
        st = self.app.wait(lambda: (lambda s: s if not s["busy"] else None)(self.state()), "the save to finish", timeout, 0.15)
        self.wait_applied(timeout)
        return st

    # ------------------------------------------------------------ pointing
    def where(self, ident):
        return self.app.where(MOD, ident)

    def click(self, ident, timeout=5.0):
        """Click a control of the dialog by id, scrolling the command list first when the control is out of view."""
        box = self.app.wait(lambda: self.where(ident), f"the dialog to draw {ident}", timeout, 0.1)
        if ident.startswith(("hk-add-", "hk-restore-", "hk-cancel-", "hk-c-", "hk-w-", "hk-wm-", "hk-on-", "hk-reassign-", "hk-keep-", "hk-r-")):
            box = self.into_view(ident, box)
        self.app.click(box["x"] + box["w"] / 2, box["y"] + box["h"] / 2)
        return box

    def into_view(self, ident, box):
        lst = self.where("hk-list")
        if not lst:
            return box
        for _ in range(40):
            mid = box["y"] + box["h"] / 2
            if lst["y"] + 4 <= mid <= lst["y"] + lst["h"] - 4:
                return box
            below = mid > lst["y"] + lst["h"] - 4
            dist = (mid - (lst["y"] + lst["h"] / 2))
            ticks = max(1, min(12, int(abs(dist) / 60)))
            self.app.run("scroll", int(lst["x"] + lst["w"] / 2), int(lst["y"] + lst["h"] / 2), "down" if below else "up", ticks)
            time.sleep(0.15)
            box = self.where(ident) or box
        raise AssertionError(f"could not scroll {ident} into view (at {box}, list {lst})")

    # ------------------------------------------------------------ what a person does
    def add(self, action):
        """Click the row's + and wait until it asks for keys."""
        self.click(f"hk-add-{action}")
        self.app.wait(lambda: self.state()["capture"] == action, f"the {action} row to wait for keys")

    def press(self, chord):
        self.app.key(chord)

    def taken(self, chord, timeout=5.0):
        """After a press while a row waited: wait until the row took the key (it stops waiting), then for the save or
        the conflict prompt to settle. Returns the state. Fails when the row still waits: the key never reached it."""
        self.app.wait(lambda: self.state()["capture"] is None, f"{chord} to be taken by the waiting row", timeout)
        return self.wait_idle()

    def add_key(self, action, chord):
        """+ then the chord, then wait for the save (or the conflict prompt) to settle."""
        self.add(action)
        self.press(chord)
        return self.wait_idle()

    def chip(self, action, chord, kind=None):
        for c in self.row(action)["chips"]:
            if c["chord"] == chord and (kind is None or c["kind"] == kind):
                return c
        raise AssertionError(f"the {action} row shows no key {chord} ({kind or 'any kind'}): {[(c['kind'], c['chord']) for c in self.row(action)['chips']]}")

    def remove(self, action, chord):
        """Click the x on a key of a row."""
        c = self.chip(action, chord)
        if not c["removable"]:
            raise AssertionError(f"the key {chord} of {action} has no x (it is {c['kind']}, from {c['from']})")
        self.click(f"{c['id']}-x")
        return self.wait_idle()

    def restore(self, action):
        self.click(f"hk-restore-{action}")
        return self.wait_idle()

    def reassign(self, action):
        self.click(f"hk-reassign-{action}")
        return self.wait_idle()

    def keep(self, action):
        """Cancel a conflict prompt with its Cancel button."""
        self.click(f"hk-keep-{action}")
        self.app.wait(lambda: self.state()["pending"] is None, "the conflict prompt to go")

    def filter(self, text):
        """Type into the filter box."""
        self.click("hk-filter")
        if self.state()["filter"]:
            self.click("hk-filter-clear")
            self.app.wait(lambda: self.state()["filter"] == "", "the filter to clear")
        if text:
            self.app.type(text)
            self.app.wait(lambda: self.state()["filter"] == text, f"the filter to read {text!r}")

    def assigned(self, which):
        self.click(f"as-{which}")
        self.app.wait(lambda: self.state()["assigned"] == which, f"the list to show {which}")

    def subtab(self, which):
        self.click(f"hk-sub-{which}")
        self.app.wait(lambda: self.state()["section"] == which, f"the {which} sub-tab")

    def scope(self, name):
        """Pick a scope in the scope menu, with the pointer."""
        self.click("hk-scope")
        self.app.wait(lambda: "ob-menu" in self.app.overlays(), "the scope menu to open")
        index = SCOPES.index(name) if name in SCOPES else None
        if index is None:
            raise AssertionError(f"scope {name} is not one of the fixed four")
        self.app.arm("ob-menu")
        self.app.click_id("ob-menu", f"mi-{index}")
        self.app.wait(lambda: self.state()["scope"] == name, f"the scope to be {name}")
        self.app.wait(lambda: "ob-menu" not in self.app.overlays(), "the scope menu to close")

    def show_all(self):
        """In a panel scope: list every command, not only the panel's own."""
        if not self.state()["showAll"]:
            self.click("hk-showall")
            self.app.wait(lambda: self.state()["showAll"], "the list to show every command")


class HotkeysCase(E2ECase):
    """A Hotkeys scenario: the dialog is open on the Hotkeys tab, Vaultr layout scope, empty filter."""

    def setUp(self):
        super().setUp()
        self.hk = Hotkeys(self.app)
        self.before = self.app.read_keys()
        self.hk.open()

    def edited(self, removed=(), added=()):
        """keys.json differs from what the test started with by exactly these entries."""
        after = self.app.read_keys()
        self.assertFileEdit(self.before, after, removed, added)
        return after

    def unchanged(self):
        self.assertEqual(self.app.read_keys(), self.before, "keys.json must not change")

    def own(self, action):
        return self.hk.chords(action, "own")

    def footer(self):
        return self.hk.state()["footer"]

    def start_from(self, keys):
        """Start this scenario over from another keys.json text."""
        self.app.reset(keys)
        self.before = keys
        self.hk.open()

    def with_binding(self, sec, chord, action):
        """The fixture with one more binding at the end of a section (the section is added when missing)."""
        import json
        data = json.loads(self.app.read_keys())
        data.setdefault(sec, {})[chord] = action
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"

    def second_tab(self):
        """Open a second tab in the suite's space (so that closing one can be seen)."""
        self.app.do("tab.new", "--folder", "/tmp")
        self.app.wait(lambda: len(self.app.tabs()) == 2, "the second tab")

    def sessions_focus(self):
        """Give the keyboard to the Sessions panel."""
        self.app.do("ob-sessions.focus")
        time.sleep(0.2)
