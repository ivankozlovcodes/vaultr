"""The quick path: the Hotkeys scenarios to run after every change (under three minutes, one app start).

One or two scenarios per area that has broken before: capturing an unbound chord, a chord bound in the same scope
and in another scope, remove, restore default, Escape and Backspace while a row waits, the dialog staying open, and
turning off a default or inherited key. Every edit is checked three ways: keys.json changed by exactly the expected
lines, the dialog shows the new state without being reopened, and the app obeys (the chord is pressed with the dialog
closed: the new command runs, the old one does not).

    VAULTR_E2E_DRIVER=<driver> python3 test/run.py e2e-quick
"""
from .harness import LAYOUT_SCOPE, entry, section
from .hotkeys import HotkeysCase, LEFT, RIGHT, SWITCHER, SPLIT_DOWN, NEW_TAB, CLOSE_TAB, OFF


class Capture(HotkeysCase):
    def test_unbound_chord(self):
        """+ then an unbound chord | one line added after the command's other keys; the row shows it; both keys run the command"""
        self.hk.add_key(RIGHT, "ctrl-alt-y")
        after = self.edited(added=[entry("ctrl-alt-y", RIGHT)])
        rows = section(after, LAYOUT_SCOPE)
        self.assertEqual(rows[rows.index(("ctrl-shift-b", RIGHT)) + 1], ("ctrl-alt-y", RIGHT))
        self.assertEqual(self.own(RIGHT), ["ctrl-shift-b", "ctrl-alt-y"])
        self.assertEqual(self.footer(), "Saved: Ctrl + Alt + Y → Toggle right sidebar · Vaultr layout")
        self.hk.close()
        self.assertEffect("ctrl-alt-y", {"right"})
        self.assertEffect("ctrl-shift-b", {"right"})

    def test_chord_bound_in_the_same_scope_asks_then_reassigns(self):
        """+ then a chord another command has in this scope, then Reassign | the old command does not run and the dialog stays open; nothing is written until Reassign; then the chord runs the new command only"""
        before = self.fx.snapshot()
        st = self.hk.add_key(SWITCHER, "ctrl-b")
        self.assertEqual(self.fx.diff(before, self.fx.snapshot()), set(), "pressing Ctrl+B for the row must not toggle the sidebar")
        self.assertTrue(self.hk.is_open())
        self.assertEqual(st["pending"], {"action": SWITCHER, "chord": "ctrl-b", "others": [LEFT]})
        self.unchanged()
        self.hk.reassign(SWITCHER)
        self.edited(removed=[entry("ctrl-b", LEFT)], added=[entry("ctrl-b", SWITCHER)])
        self.assertEqual((self.own(SWITCHER), self.own(LEFT)), (["ctrl-p", "ctrl-b"], []))
        self.assertEqual(self.footer(), "Saved: Ctrl + B → Open quick switcher · Vaultr layout (taken from Toggle left sidebar)")
        self.hk.close()
        self.assertEffect("ctrl-b", {"switcher"})

    def test_chord_bound_in_another_scope_is_taken_for_this_one(self):
        """+ then a chord All layouts uses (a Herdr key) | the Herdr command does not run and the dialog stays open; saved without a prompt; the Herdr row shows its key overridden; the chord runs the new command"""
        before = self.fx.snapshot()
        self.hk.add_key(LEFT, "ctrl-shift-t")
        self.assertEqual(self.fx.diff(before, self.fx.snapshot()), set(), "pressing Ctrl+Shift+T for the row must not open a tab")
        self.assertTrue(self.hk.is_open())
        self.edited(added=[entry("ctrl-shift-t", LEFT)])
        self.assertEqual(self.own(LEFT), ["ctrl-b", "ctrl-shift-t"])
        herdr = self.hk.chip(NEW_TAB, "ctrl-shift-t")
        self.assertEqual((herdr["kind"], herdr["from"], herdr["over"]), ("inherited", "global", LEFT))
        self.hk.close()
        self.assertEffect("ctrl-shift-t", {"left"})

    def test_no_bound_chord_runs_while_a_row_waits(self):
        """chords that open or close things (settings, switcher, palette, new tab, sidebars), pressed while a row waits | none runs its command; the dialog stays open; each press is answered"""
        base = self.fx.snapshot()
        for chord in ("ctrl-,", "ctrl-p", "ctrl-shift-p", "ctrl-shift-b", "ctrl-shift-w", "ctrl-alt-k"):
            self.hk.add(LEFT)
            self.hk.press(chord)
            st = self.hk.taken(chord)
            self.assertEqual(self.fx.diff(base, self.fx.snapshot()), set(), f"{chord} ran a command while the row waited")
            self.assertEqual(self.app.overlays(), ["ob-settings"], f"after {chord}")
            if st["pending"]:
                self.hk.keep(LEFT)
            else:
                self.hk.remove(LEFT, chord)
        self.unchanged()

    def test_bound_chord_is_still_taken_after_keys_json_was_saved(self):
        """a save (the app reloads keys.json), then + and a chord of this layout | the chord is asked about, not run: after a reload the app's own binding must not win over the waiting row"""
        self.hk.add_key(RIGHT, "ctrl-alt-y")
        self.hk.remove(RIGHT, "ctrl-alt-y")
        before = self.fx.snapshot()
        for chord, owner in (("ctrl-p", SWITCHER), ("ctrl-b", LEFT)):
            self.hk.add(SPLIT_DOWN)
            self.hk.press(chord)
            st = self.hk.taken(chord)
            self.assertEqual(self.fx.diff(before, self.fx.snapshot()), set(), f"{chord} ran its command")
            self.assertEqual(st["pending"], {"action": SPLIT_DOWN, "chord": chord, "others": [owner]})
            self.hk.keep(SPLIT_DOWN)
        self.unchanged()

    def test_escape_cancels_and_backspace_clears(self):
        """+ then Escape; + then Backspace | Escape: nothing written, the dialog stays open. Backspace: every key of the row is removed and no longer runs the command"""
        self.hk.add(SPLIT_DOWN)
        self.hk.press("escape")
        self.app.wait(lambda: self.hk.state()["capture"] is None, "the row to stop waiting")
        self.assertTrue(self.hk.is_open())
        self.unchanged()
        self.hk.add(SPLIT_DOWN)
        self.hk.press("backspace")
        self.hk.wait_idle()
        self.assertTrue(self.hk.is_open())
        self.edited(removed=[entry("ctrl-shift-\\", SPLIT_DOWN), entry("ctrl-|", SPLIT_DOWN)])
        self.assertEqual(self.own(SPLIT_DOWN), [])
        self.assertEqual(self.footer(), "Cleared the keys of Split down · Vaultr layout")
        self.hk.close()
        self.assertEffect("ctrl-shift-\\", set())


class RemoveAndRestore(HotkeysCase):
    def test_x_removes_a_key_and_restore_brings_it_back(self):
        """x on a key, then Restore | removed: one line gone, the row offers Restore, the chord no longer runs the command; restored: the file is byte for byte what it was and the chord runs again"""
        self.hk.remove(LEFT, "ctrl-b")
        self.edited(removed=[entry("ctrl-b", LEFT)])
        row = self.hk.row(LEFT)
        self.assertEqual(([c["chord"] for c in row["chips"]], row["restore"]), ([], True))
        self.assertEqual(self.footer(), "Removed Ctrl + B from Toggle left sidebar · Vaultr layout")
        self.hk.close()
        self.assertEffect("ctrl-b", set())
        self.hk.open()
        self.hk.restore(LEFT)
        self.unchanged()
        self.assertEqual(self.own(LEFT), ["ctrl-b"])
        self.assertEqual(self.footer(), "Restored the default keys of Toggle left sidebar · Vaultr layout")
        self.hk.close()
        self.assertEffect("ctrl-b", {"left"})

    def test_restore_takes_the_default_back_from_another_command(self):
        """Restore when another command now holds the default chord | the chord returns to its default command; the footer names who lost it"""
        self.hk.add_key(SWITCHER, "ctrl-b")
        self.hk.reassign(SWITCHER)
        self.hk.restore(LEFT)
        self.unchanged()
        self.assertEqual((self.own(LEFT), self.own(SWITCHER)), (["ctrl-b"], ["ctrl-p"]))
        self.assertEqual(self.footer(), "Restored the default keys of Toggle left sidebar · Vaultr layout (taken from Open quick switcher)")
        self.hk.close()
        self.assertEffect("ctrl-b", {"left"})


class UnsetADefault(HotkeysCase):
    """"I can't unset the default": Vaultr layout scope, filter `close`, Close tab with a dim key tagged global."""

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

    def test_x_on_an_inherited_key_turns_it_off_here(self):
        """x on the dim (inherited) key of a Herdr command, from its row in the Vaultr layout | the dim key has an x; one line is added to the layout that gives the key to the program; the row shows the key turned off; the chord no longer runs the command; All layouts keeps its line"""
        self.hk.close()
        self.assertTrue(self.closes_a_tab(), "before: Ctrl+Shift+W closes a tab")
        self.hk.open()
        self.hk.filter("close")
        chip = self.hk.chip(CLOSE_TAB, "ctrl-shift-w")
        self.assertEqual((chip["kind"], chip["from"], chip["over"]), ("inherited", "global", None))
        self.assertTrue(chip["removable"], "the dim key has an x")
        self.hk.remove(CLOSE_TAB, "ctrl-shift-w")
        after = self.edited(added=[entry("ctrl-shift-w", OFF)])
        self.assertIn(("ctrl-shift-w", OFF), section(after, LAYOUT_SCOPE))
        self.assertIn(("ctrl-shift-w", CLOSE_TAB), section(after, "global"))
        chip = self.hk.chip(CLOSE_TAB, "ctrl-shift-w")
        self.assertEqual((chip["kind"], chip["over"], chip["removable"]), ("inherited", OFF, False))
        self.assertEqual([(w["text"], w["button"]) for w in self.hk.row(CLOSE_TAB)["warns"]],
                         [("Ctrl + Shift + W (global) is turned off in the Vaultr layout", "Turn on")])
        self.assertEqual(self.footer(), "Turned off Ctrl + Shift + W (Close tab) in the Vaultr layout")
        self.hk.close()
        self.assertFalse(self.closes_a_tab(), "after: Ctrl+Shift+W no longer closes a tab")

    def test_turn_on_puts_the_key_back(self):
        """Turn on, on a key that was turned off | the file is byte for byte what it was; the row shows the dim key with its x again; the chord runs the command again"""
        self.hk.filter("close")
        self.hk.remove(CLOSE_TAB, "ctrl-shift-w")
        self.hk.click(self.hk.row(CLOSE_TAB)["warns"][0]["id"].replace("hk-w-", "hk-on-"))
        self.hk.wait_idle()
        self.unchanged()
        chip = self.hk.chip(CLOSE_TAB, "ctrl-shift-w")
        self.assertEqual((chip["over"], chip["removable"]), (None, True))
        self.assertEqual(self.footer(), "Turned on Ctrl + Shift + W (Close tab) in the Vaultr layout")
        self.hk.close()
        self.assertTrue(self.closes_a_tab())

    def test_removing_a_herdr_default_under_all_layouts(self):
        """All layouts scope, x on a Herdr default | its line leaves "global"; the app does not put it back (asked again after two more reloads of keys.json); the chord no longer runs the command"""
        self.hk.scope("global")
        self.hk.remove(CLOSE_TAB, "ctrl-shift-w")
        self.edited(removed=[entry("ctrl-shift-w", CLOSE_TAB)])
        self.assertEqual(self.own(CLOSE_TAB), [])
        self.assertFalse(self.hk.row(CLOSE_TAB)["restore"], "Vaultr does not know Herdr's defaults: no Restore in this scope")
        self.hk.add_key(NEW_TAB, "ctrl-alt-y")
        self.hk.remove(NEW_TAB, "ctrl-alt-y")
        self.assertNotIn("ctrl-shift-w", self.hk.live()["global"])
        self.edited(removed=[entry("ctrl-shift-w", CLOSE_TAB)])
        self.hk.close()
        self.assertFalse(self.closes_a_tab())
