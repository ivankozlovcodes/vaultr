"""Hotkeys, end to end: the dialog itself (filter, Assigned, sub-tabs, closing) and its safety while a row waits."""
import json
import time

from .harness import LAYOUT_SCOPE, entry, fixture_keys, section
from .hotkeys import HotkeysCase, LEFT, RIGHT, SWITCHER, UNBOUND, NEW_TAB


class View(HotkeysCase):
    def test_filter_by_name_and_by_key(self):
        """filter box, text typed | by words of the title; by a key spelled ctrl+b; no match shows nothing; the clear button lists all again"""
        total = self.hk.state()["total"]
        self.hk.filter("sidebar")
        self.assertEqual(self.hk.state()["rows"], [LEFT, RIGHT, "layout.toggle:sidebar"])
        self.hk.filter("ctrl+b")
        self.assertEqual(self.hk.state()["rows"], [LEFT])
        self.hk.filter("zzqq")
        self.assertEqual(self.hk.state()["shown"], 0)
        self.hk.click("hk-filter-clear")
        self.app.wait(lambda: self.hk.state()["shown"] == total, "every command to be listed again")
        self.unchanged()

    def test_assigned_and_unassigned(self):
        """All / Assigned / Unassigned | Assigned lists rows with a working key (own or inherited); Unassigned the rest; together they are All"""
        total = self.hk.state()["total"]
        self.hk.assigned("assigned")
        assigned = self.hk.state()["rows"]
        self.assertIn(LEFT, assigned)       # its own key
        self.assertIn(NEW_TAB, assigned)    # inherited from All layouts
        self.assertNotIn(UNBOUND, assigned)
        self.assertNotIn("layout.toggle:sidebar", assigned)  # its only key is overridden by the layout
        self.hk.assigned("unassigned")
        unassigned = self.hk.state()["rows"]
        self.assertIn(UNBOUND, unassigned)
        self.assertIn("layout.toggle:sidebar", unassigned)
        self.assertEqual(len(assigned) + len(unassigned), total)
        self.assertEqual(set(assigned) & set(unassigned), set())
        self.hk.assigned("all")
        self.assertEqual(self.hk.state()["shown"], total)

    def test_layout_sub_tab_gives_a_plain_ctrl_key_back(self):
        """Layout sub-tab, Give back on Ctrl+B | the layout's line is removed; the key no longer runs the command (programs get it)"""
        self.hk.subtab("layout")
        self.hk.click("lt-give-ctrl-b")
        self.hk.wait_idle()
        self.edited(removed=[entry("ctrl-b", LEFT)])
        self.assertIsNone(self.hk.where("lt-give-ctrl-b"), "the given-back key leaves the list")
        self.hk.subtab("hotkeys")
        self.assertEqual(self.own(LEFT), [])
        self.hk.close()
        self.assertEffect("ctrl-b", set())

    def test_layout_sub_tab_window_buttons(self):
        """Layout sub-tab, Window buttons: Always | the choice is stored in shared ob.settings.windowButtons; keys.json untouched"""
        self.hk.subtab("layout")
        self.hk.click("wb-always")
        self.app.wait(lambda: (self.app.shared("ob.settings") or {}).get("windowButtons") == "always", "the choice to be stored")
        self.hk.click("wb-auto")
        self.app.wait(lambda: (self.app.shared("ob.settings") or {}).get("windowButtons") == "auto", "the choice to go back")
        self.unchanged()

    def test_hand_edit_of_keys_json_shows_without_reopening(self):
        """keys.json changed by hand while the dialog is open | the row shows the new key"""
        self.app.write_keys(self.before.replace('"ctrl-b": "layout.toggle:ob-left"', '"ctrl-alt-y": "layout.toggle:ob-left"'))
        self.app.wait(lambda: self.own(LEFT) == ["ctrl-alt-y"], "the row to show the hand-made change", 8)

    def test_broken_keys_json_turns_editing_off(self):
        """keys.json that is not valid JSON | a banner says so; + does not start a capture; fixing the file turns editing back on"""
        self.app.write_keys(self.before + "}")
        st = self.app.wait(lambda: (lambda s: s if s["parseError"] else None)(self.hk.state()), "the dialog to notice the broken file", 8)
        self.assertFalse(st["editable"])
        self.hk.click(f"hk-add-{LEFT}")
        time.sleep(0.4)
        self.assertIsNone(self.hk.state()["capture"])
        self.app.write_keys(self.before)
        self.app.wait(lambda: self.hk.state()["editable"], "editing to come back", 8)
        self.app.wait(lambda: not self.app.keys_error(), "keys.error to clear", 8)


class Closing(HotkeysCase):
    def test_escape_closes_an_idle_dialog(self):
        """Escape with no row waiting | the dialog closes"""
        self.hk.press("escape")
        self.app.wait(lambda: not self.hk.is_open(), "the dialog to close")

    def test_x_button_closes(self):
        """the dialog's x | the dialog closes; nothing written"""
        self.hk.close()
        self.unchanged()

    def test_escape_order_capture_then_prompt_then_dialog(self):
        """Escape, three times: while a row waits, on a conflict prompt, then idle | first ends the capture, then dismisses the prompt, then closes the dialog; nothing written"""
        self.hk.add(SWITCHER)
        self.hk.press("escape")
        self.app.wait(lambda: self.hk.state()["capture"] is None, "the capture to end")
        self.assertTrue(self.hk.is_open())
        self.hk.add_key(SWITCHER, "ctrl-b")
        self.assertIsNotNone(self.hk.state()["pending"])
        self.hk.press("escape")
        self.app.wait(lambda: self.hk.state()["pending"] is None, "the prompt to go")
        self.assertTrue(self.hk.is_open())
        self.hk.press("escape")
        self.app.wait(lambda: not self.hk.is_open(), "the dialog to close")
        self.unchanged()

    def test_escape_in_the_scope_menu_closes_only_the_menu(self):
        """Escape with the scope menu open | the menu closes; the dialog and the scope stay"""
        self.hk.click("hk-scope")
        self.app.wait(lambda: "ob-menu" in self.app.overlays(), "the scope menu")
        self.hk.press("escape")
        self.app.wait(lambda: "ob-menu" not in self.app.overlays(), "the menu to close")
        self.assertTrue(self.hk.is_open())
        self.assertEqual(self.hk.state()["scope"], LAYOUT_SCOPE)

    def test_closing_while_a_row_waits_leaves_no_capture_behind(self):
        """the dialog's x while a row waits | nothing written; reopened, no row waits; chords run their commands"""
        self.hk.add(LEFT)
        self.hk.close()
        self.unchanged()
        self.assertEffect("ctrl-b", {"left"})
        self.hk.open()
        self.assertIsNone(self.hk.state()["capture"])


class Safety(HotkeysCase):
    def test_chords_run_normally_while_the_dialog_is_open_and_idle(self):
        """dialog open, no row waiting, a bound chord pressed | its command runs; the dialog stays open"""
        got = self.fx.of("ctrl-b")
        self.assertEqual(got, {"left"})
        self.assertTrue(self.hk.is_open())
        got = self.fx.of("ctrl-b")
        self.assertEqual(got, {"left"})
        self.unchanged()

    def test_plus_on_another_row_moves_the_capture(self):
        """+ on a second row while the first waits | only the second row waits; the key goes to it"""
        self.hk.add(LEFT)
        self.hk.add(RIGHT)
        self.hk.press("ctrl-alt-y")
        self.hk.wait_idle()
        self.edited(added=[entry("ctrl-alt-y", RIGHT)])

    def test_switching_sub_tab_or_scope_ends_the_capture(self):
        """Layout sub-tab, or another scope, while a row waits | the capture ends; a chord then runs its command"""
        self.hk.add(LEFT)
        self.hk.subtab("layout")
        self.assertIsNone(self.hk.state()["capture"])
        self.hk.subtab("hotkeys")
        self.hk.add(LEFT)
        self.hk.scope("global")
        self.assertIsNone(self.hk.state()["capture"])
        got = self.fx.of("ctrl-b")
        self.assertEqual(got, {"left"})
        self.undo(got)
        self.unchanged()

    def test_no_bound_chord_runs_a_command_while_a_row_waits(self):
        """every chord of the fixture (all four sections), pressed while a row waits | each is taken by the row (saved, asked about, or refused with a reason); no command runs; the dialog stays open"""
        text = self.before
        chords = []
        for sec in json.loads(text):
            for chord, _action in section(text, sec):
                if chord not in chords:
                    chords.append(chord)
        self.assertGreater(len(chords), 40)
        base = self.fx.snapshot()
        problems = []
        for chord in chords:
            self.app.do(f"ob-settings.capture:{UNBOUND}")
            self.app.key(chord)
            time.sleep(0.15)
            now = self.fx.snapshot()
            st = self.hk.state()
            did = self.fx.diff(base, now)
            if did or now["overlays"] != base["overlays"]:
                problems.append(f"{chord}: ran {sorted(did) or now['overlays']}")
                self.undo(did)
                if not self.hk.is_open():
                    self.hk.open()
                base = self.fx.snapshot()
                continue
            if st["capture"] is not None and not st["banner"]:
                problems.append(f"{chord}: not taken (the row still waits and says nothing)")
            self.app.do("ob-settings.cancel")
            self.app.do("ob-settings.cancel")
        self.hk.wait_idle(30)
        self.assertEqual(problems, [])
        self.assertTrue(self.hk.is_open())

    def test_opening_a_sidebar_panel_does_not_steal_capture_focus(self):
        """sidebar panel opened while a row waits for keys | capture keeps keyboard focus; plain letter warns and valid chord saves"""
        self.hk.add(UNBOUND)
        self.app.do("ob-tabs.open:ob-props")
        time.sleep(0.35)
        self.hk.press("y")
        st = self.app.wait(lambda: (lambda s: s if s["banner"] else None)(self.hk.state()), "plain letter warning after sidebar open", 4.0)
        self.assertEqual(st["capture"], UNBOUND)
        self.hk.press("ctrl-alt-y")
        self.hk.wait_idle()
        self.edited(added=[entry("ctrl-alt-y", UNBOUND)])
        self.assertEqual(self.own(UNBOUND), ["ctrl-alt-y"])

    def test_focusing_filter_while_capturing_ends_capture(self):
        """clicking Filter while a row waits for keys | capture ends cleanly instead of staying stuck while typing"""
        self.hk.add(LEFT)
        self.hk.click("hk-filter")
        self.app.wait(lambda: self.hk.state()["capture"] is None, "capture to end when Filter takes focus", 4.0)
        self.unchanged()
