"""Hotkeys, end to end: every way a person edits a key, checked three ways each time.

For every edit: keys.json changed by exactly the expected lines, the dialog shows the new state without being
reopened, and the app obeys it (the chord is pressed with the dialog closed: the new command runs, the old one does
not). MATRIX.md lists every scenario; each test's docstring is its row (`scenario | what is asserted`).
"""
from .harness import LAYOUT_SCOPE, entry, section
from .hotkeys import HotkeysCase, LEFT, RIGHT, SWITCHER, SPLIT_DOWN, NEW_TAB


class Add(HotkeysCase):
    def test_add_unbound_chord(self):
        """+ then an unbound chord (letter) | one line added to the scope; the row shows the key; both keys run the command"""
        self.hk.add_key(RIGHT, "ctrl-alt-y")
        self.edited(added=[entry("ctrl-alt-y", RIGHT)])
        rows = section(self.app.read_keys(), LAYOUT_SCOPE)
        self.assertEqual(rows[rows.index(("ctrl-shift-b", RIGHT)) + 1], ("ctrl-alt-y", RIGHT), "the new key goes right after the command's last key")
        self.assertEqual(self.own(RIGHT), ["ctrl-shift-b", "ctrl-alt-y"])
        self.assertEqual(self.footer(), "Saved: Ctrl + Alt + Y → Toggle right sidebar · Vaultr layout")
        self.hk.close()
        self.assertEffect("ctrl-alt-y", {"right"})
        self.assertEffect("ctrl-shift-b", {"right"})

    def test_add_chord_of_another_scope_overrides_it_here(self):
        """+ then a chord All layouts uses (a Herdr key) | saved without a prompt; the Herdr row shows its key struck through; the chord runs the new command, not the Herdr one"""
        self.hk.add_key(LEFT, "ctrl-shift-t")
        self.edited(added=[entry("ctrl-shift-t", LEFT)])
        self.assertEqual(self.own(LEFT), ["ctrl-b", "ctrl-shift-t"])
        herdr = self.hk.chip(NEW_TAB, "ctrl-shift-t")
        self.assertEqual((herdr["kind"], herdr["from"], herdr["over"]), ("inherited", "global", LEFT))
        self.hk.close()
        self.assertEffect("ctrl-shift-t", {"left"})

    def test_add_same_chord_to_the_same_command(self):
        """+ then a chord the row already has | nothing is written; the footer says so"""
        self.hk.add_key(LEFT, "ctrl-b")
        self.unchanged()
        self.assertEqual(self.own(LEFT), ["ctrl-b"])
        self.assertEqual(self.footer(), "Nothing to change")
        self.hk.close()
        self.assertEffect("ctrl-b", {"left"})

    def test_conflict_prompt_reassign(self):
        """+ then a chord another command has in this scope, then Reassign | nothing written until Reassign; then the chord moves; it runs the new command only"""
        st = self.hk.add_key(SWITCHER, "ctrl-b")
        self.assertEqual(st["pending"], {"action": SWITCHER, "chord": "ctrl-b", "others": [LEFT]})
        self.unchanged()
        self.assertTrue(self.hk.is_open())
        self.hk.reassign(SWITCHER)
        self.edited(removed=[entry("ctrl-b", LEFT)], added=[entry("ctrl-b", SWITCHER)])
        self.assertEqual(self.own(SWITCHER), ["ctrl-p", "ctrl-b"])
        self.assertEqual(self.own(LEFT), [])
        self.assertEqual(self.footer(), "Saved: Ctrl + B → Open quick switcher · Vaultr layout (taken from Toggle left sidebar)")
        self.hk.close()
        self.assertEffect("ctrl-b", {"switcher"})

    def test_conflict_prompt_cancel(self):
        """+ then a taken chord, then Cancel | nothing written; the prompt goes; the chord still runs the old command"""
        self.hk.add_key(SWITCHER, "ctrl-b")
        self.assertIsNotNone(self.hk.state()["pending"])
        self.hk.keep(SWITCHER)
        self.unchanged()
        self.assertEqual(self.own(SWITCHER), ["ctrl-p"])
        self.assertEqual(self.own(LEFT), ["ctrl-b"])
        self.hk.close()
        self.assertEffect("ctrl-b", {"left"})


class Remove(HotkeysCase):
    def test_remove_key_with_x(self):
        """x on a key | one line removed; the row loses the key and offers Restore; the chord no longer runs the command"""
        self.hk.remove(LEFT, "ctrl-b")
        self.edited(removed=[entry("ctrl-b", LEFT)])
        row = self.hk.row(LEFT)
        self.assertEqual([c["chord"] for c in row["chips"]], [])
        self.assertTrue(row["restore"])
        self.assertEqual(self.footer(), "Removed Ctrl + B from Toggle left sidebar · Vaultr layout")
        self.hk.close()
        self.assertEffect("ctrl-b", set())

    def test_backspace_clears_every_key_of_the_row(self):
        """+ then Backspace | every key of the row is removed from the scope; neither chord runs the command"""
        self.hk.add(SPLIT_DOWN)
        self.hk.press("backspace")
        self.hk.wait_idle()
        self.edited(removed=[entry("ctrl-shift-\\", SPLIT_DOWN), entry("ctrl-|", SPLIT_DOWN)])
        self.assertEqual(self.own(SPLIT_DOWN), [])
        self.assertIsNone(self.hk.state()["capture"])
        self.assertEqual(self.footer(), "Cleared the keys of Split down · Vaultr layout")
        self.hk.close()
        self.assertEffect("ctrl-shift-\\", set())

    def test_escape_cancels_the_capture(self):
        """+ then Escape | nothing written; the row stops waiting; the dialog stays open"""
        self.hk.add(LEFT)
        self.hk.press("escape")
        self.app.wait(lambda: self.hk.state()["capture"] is None, "the row to stop waiting")
        self.assertTrue(self.hk.is_open())
        self.unchanged()

    def test_cancel_button_ends_the_capture(self):
        """+ then the row's x (Cancel) | nothing written; the row stops waiting"""
        self.hk.add(LEFT)
        self.hk.click(f"hk-cancel-{LEFT}")
        self.app.wait(lambda: self.hk.state()["capture"] is None, "the row to stop waiting")
        self.unchanged()


class Restore(HotkeysCase):
    def test_restore_default_after_clearing(self):
        """Restore on a row whose Vaultr keys were cleared | the file is byte for byte what it was; the chords run the command again"""
        self.hk.add(SPLIT_DOWN)
        self.hk.press("backspace")
        self.hk.wait_idle()
        self.assertTrue(self.hk.row(SPLIT_DOWN)["restore"])
        self.hk.restore(SPLIT_DOWN)
        self.unchanged()
        self.assertEqual(self.own(SPLIT_DOWN), ["ctrl-shift-\\", "ctrl-|"])
        self.assertFalse(self.hk.row(SPLIT_DOWN)["restore"])
        self.assertEqual(self.footer(), "Restored the default keys of Split down · Vaultr layout")
        self.hk.close()
        self.assertEffect("ctrl-shift-\\", {"pane+"})

    def test_restore_takes_the_default_back_from_another_command(self):
        """Restore when another command now holds the default chord | the chord returns to its default command and the footer names who lost it"""
        self.hk.add_key(SWITCHER, "ctrl-b")
        self.hk.reassign(SWITCHER)
        self.hk.restore(LEFT)
        self.unchanged()
        self.assertEqual(self.own(LEFT), ["ctrl-b"])
        self.assertEqual(self.own(SWITCHER), ["ctrl-p"])
        self.assertEqual(self.footer(), "Restored the default keys of Toggle left sidebar · Vaultr layout (taken from Open quick switcher)")
        self.hk.close()
        self.assertEffect("ctrl-b", {"left"})

    def test_restore_removes_an_extra_key(self):
        """Restore on a row with a key added to its defaults | the extra key is removed, the defaults stay"""
        self.hk.add_key(LEFT, "ctrl-alt-y")
        self.assertTrue(self.hk.row(LEFT)["restore"])
        self.hk.restore(LEFT)
        self.unchanged()
        self.hk.close()
        self.assertEffect("ctrl-alt-y", set())
        self.assertEffect("ctrl-b", {"left"})
