"""Hotkeys, end to end: making a default or inherited key stop working ("I can't unset the default").

What a person tries, from the row they are looking at in the Vaultr layout scope (filter `close`, rows Close tab and
Close pane with a dim key tagged global): the x on the dim key, Restore, switching to All layouts and removing it
there. Each is recorded here with what it does to keys.json and to what the app really does.
"""
from .harness import LAYOUT_SCOPE, SESSIONS_SCOPE, entry, section
from .hotkeys import HotkeysCase, LEFT, RIGHT, CLOSE_TAB, NEW_TAB, OFF

CLOSE_PANE = "pane.close"


class Unset(HotkeysCase):
    def closes_a_tab(self, chord="ctrl-shift-w"):
        """Whether pressing the chord closes a tab (a second tab is opened first, and put back after). With the
        dialog closed: while a dialog is open, the app's Close tab closes the dialog instead."""
        self.assertFalse(self.hk.is_open())
        self.second_tab()
        got = self.fx.of(chord)
        if "tab-" not in got:
            self.app.do("tab.close", "--id", self.app.tabs()[1]["id"])
            self.app.wait(lambda: len(self.app.tabs()) == 1, "the second tab to close")
        self.app.focus_terminal()
        return got == {"tab-"}

    def test_the_reported_screen(self):
        """the report: Vaultr layout, filter close | rows Close tab and Close pane show a dim key tagged global, each with an x that turns it off here"""
        self.hk.filter("close")
        self.assertEqual(self.hk.state()["rows"], ["ob-sessions.close", CLOSE_TAB, CLOSE_PANE, "space.close", "window.close"])
        for action, chord in ((CLOSE_TAB, "ctrl-shift-w"), (CLOSE_PANE, "ctrl-shift-x")):
            chip = self.hk.chip(action, chord)
            self.assertEqual((chip["kind"], chip["from"], chip["over"]), ("inherited", "global", None))
            self.assertTrue(chip["removable"], f"the dim key of {action} has an x")
            self.assertFalse(self.hk.row(action)["restore"])

    def test_x_on_an_inherited_key_turns_it_off_in_this_scope(self):
        """x on the dim (inherited) key of a Herdr command, in the Vaultr layout | one line added to the layout that gives the key to the program; the row shows the key off, with Turn on; the chord no longer runs the command; All layouts keeps its line"""
        self.hk.close()
        self.assertTrue(self.closes_a_tab(), "before: Ctrl+Shift+W closes a tab")
        self.hk.open()
        self.hk.filter("close")
        self.hk.remove(CLOSE_TAB, "ctrl-shift-w")
        after = self.edited(added=[entry("ctrl-shift-w", OFF)])
        self.assertIn(("ctrl-shift-w", OFF), section(after, LAYOUT_SCOPE))
        self.assertIn(("ctrl-shift-w", CLOSE_TAB), section(after, "global"))
        chip = self.hk.chip(CLOSE_TAB, "ctrl-shift-w")
        self.assertEqual((chip["kind"], chip["over"], chip["removable"]), ("inherited", OFF, False))
        row = self.hk.row(CLOSE_TAB)
        self.assertEqual([(w["text"], w["button"]) for w in row["warns"]], [("Ctrl + Shift + W (global) is turned off in the Vaultr layout", "Turn on")])
        self.assertEqual(self.footer(), "Turned off Ctrl + Shift + W (Close tab) in the Vaultr layout")
        self.assertEqual(self.hk.live()[LAYOUT_SCOPE]["ctrl-shift-w"], OFF)
        self.hk.close()
        self.assertFalse(self.closes_a_tab(), "after: Ctrl+Shift+W no longer closes a tab")

    def test_turn_on_puts_an_off_key_back(self):
        """Turn on, on a key that was turned off | the file is byte for byte what it was; the row shows the dim key again; the chord runs the command again"""
        self.hk.filter("close")
        self.hk.remove(CLOSE_TAB, "ctrl-shift-w")
        row = self.hk.row(CLOSE_TAB)
        self.hk.click(row["warns"][0]["id"].replace("hk-w-", "hk-on-"))
        self.hk.wait_idle()
        self.unchanged()
        chip = self.hk.chip(CLOSE_TAB, "ctrl-shift-w")
        self.assertEqual((chip["over"], chip["removable"]), (None, True))
        self.assertEqual(self.footer(), "Turned on Ctrl + Shift + W (Close tab) in the Vaultr layout")
        self.hk.close()
        self.assertTrue(self.closes_a_tab())

    def test_turned_off_keys_are_not_listed_as_typing_commands(self):
        """after turning a key off | the "Send the key to the program" row lists it as its own key, where x also turns it back on"""
        self.hk.remove(CLOSE_TAB, "ctrl-shift-w")
        self.assertEqual(self.own(OFF), ["ctrl-shift-w"])
        self.hk.remove(OFF, "ctrl-shift-w")
        self.unchanged()

    def test_restore_on_the_row_does_not_touch_an_inherited_key(self):
        """Restore, on a Herdr command's row in the Vaultr layout | only offered when the row has a key of its own here; it removes that key and leaves the inherited one working"""
        self.assertFalse(self.hk.row(CLOSE_TAB)["restore"])
        self.hk.add_key(CLOSE_TAB, "ctrl-alt-y")
        self.assertTrue(self.hk.row(CLOSE_TAB)["restore"])
        self.hk.restore(CLOSE_TAB)
        self.unchanged()
        self.assertEqual(self.footer(), "Restored the default keys of Close tab · Vaultr layout")
        self.hk.close()
        self.assertTrue(self.closes_a_tab(), "the inherited key still works after Restore")

    def test_removing_a_herdr_default_under_all_layouts(self):
        """All layouts scope, x on a Herdr default | its line leaves "global"; the app does not put it back (keys() after two more reloads); the chord no longer runs; + and the chord brings it back"""
        self.hk.scope("global")
        self.hk.remove(CLOSE_TAB, "ctrl-shift-w")
        self.edited(removed=[entry("ctrl-shift-w", CLOSE_TAB)])
        self.assertEqual(self.own(CLOSE_TAB), [])
        self.assertFalse(self.hk.row(CLOSE_TAB)["restore"], "Vaultr does not know Herdr's defaults, so no Restore here")
        self.hk.add_key(NEW_TAB, "ctrl-alt-y")
        self.hk.remove(NEW_TAB, "ctrl-alt-y")
        self.assertNotIn("ctrl-shift-w", self.hk.live()["global"])
        self.edited(removed=[entry("ctrl-shift-w", CLOSE_TAB)])
        self.hk.close()
        self.assertFalse(self.closes_a_tab())
        self.hk.open()
        self.hk.scope("global")
        self.hk.add_key(CLOSE_TAB, "ctrl-shift-w")
        self.assertEqual(self.own(CLOSE_TAB), ["ctrl-shift-w"])
        self.hk.close()
        self.assertTrue(self.closes_a_tab())

    def test_removing_a_vaultr_default_and_restoring_it(self):
        """x on a Vaultr default that shadows a Herdr key (Ctrl+Shift+B) | the line is removed; the Herdr command behind it takes the chord (the row says so); Restore puts the Vaultr key back"""
        self.hk.remove(RIGHT, "ctrl-shift-b")
        self.edited(removed=[entry("ctrl-shift-b", RIGHT)])
        behind = self.hk.chip("layout.toggle:sidebar", "ctrl-shift-b")
        self.assertEqual((behind["kind"], behind["from"], behind["over"]), ("inherited", "global", None))
        self.assertTrue(self.hk.row(RIGHT)["restore"])
        self.hk.close()
        mark = self.app.log_mark()
        got = self.fx.of("ctrl-shift-b")
        self.assertNotIn("right", got, "the Vaultr command no longer runs")
        self.assertTrue(got <= {"overlay:toast"}, f"unexpected effect: {got}")
        self.assertIn('no node "sidebar"', self.app.log_since(mark), "the Herdr command behind it took the chord")
        self.app.close_overlays()
        self.hk.open()
        self.hk.restore(RIGHT)
        self.unchanged()
        self.hk.close()
        self.assertEffect("ctrl-shift-b", {"right"})

    def test_an_overridden_inherited_key_has_no_x(self):
        """a dim key another command already overrides here (struck through) | no x: it does not run, so there is nothing to turn off"""
        chip = self.hk.chip("layout.toggle:sidebar", "ctrl-shift-b")
        self.assertEqual((chip["kind"], chip["over"], chip["removable"]), ("inherited", RIGHT, False))

    def test_turn_off_in_terminals(self):
        """In terminals scope, x on a key inherited from the Vaultr layout | one line added to "terminal"; in a terminal the key no longer runs the command; elsewhere it still does"""
        self.hk.scope("terminal")
        self.hk.remove(LEFT, "ctrl-b")
        after = self.edited(added=[entry("ctrl-b", OFF)])
        self.assertIn(("ctrl-b", OFF), section(after, "terminal"))
        self.assertEqual(self.footer(), "Turned off Ctrl + B (Toggle left sidebar) in terminals")
        self.hk.close()
        self.assertEffect("ctrl-b", set())
        self.sessions_focus()
        got = self.fx.of("ctrl-b")
        self.assertEqual(got, {"left"})
        self.undo(got)

    def test_turn_off_in_the_sessions_panel(self):
        """Sessions panel scope, x on an inherited key | one line added to the panel's section; with the panel focused the key no longer runs the command; in a terminal it still does"""
        self.hk.scope(SESSIONS_SCOPE)
        self.hk.show_all()
        self.hk.remove(LEFT, "ctrl-b")
        after = self.edited(added=[entry("ctrl-b", OFF)])
        self.assertIn(("ctrl-b", OFF), section(after, SESSIONS_SCOPE))
        self.hk.close()
        self.sessions_focus()
        self.assertEqual(self.fx.of("ctrl-b"), set())
        self.app.focus_terminal()
        self.assertEffect("ctrl-b", {"left"})
