"""Hotkeys, end to end: the four scopes (Vaultr layout, All layouts, In terminals, Sessions panel)."""
from .harness import LAYOUT_SCOPE, SESSIONS_SCOPE, entry, section
from .hotkeys import HotkeysCase, LEFT, RIGHT, NEW_TAB

WARN_PANEL = "This key will only work while the Sessions panel has focus. Add it to Vaultr layout instead?"


class ScopePicker(HotkeysCase):
    def test_scope_picker_switches_between_the_four_scopes(self):
        """scope picker, each scope picked with the pointer | the list shows that scope's own and inherited keys"""
        self.hk.scope("global")
        self.assertEqual(self.own(NEW_TAB), ["ctrl-shift-t"])
        self.assertEqual(self.hk.chips(LEFT), [], "All layouts inherits nothing")
        self.hk.scope("terminal")
        self.assertEqual(self.own("terminal.copy"), ["ctrl-shift-c"])
        inherited = self.hk.chip(LEFT, "ctrl-b")
        self.assertEqual((inherited["kind"], inherited["from"]), ("inherited", LAYOUT_SCOPE))
        self.hk.scope(SESSIONS_SCOPE)
        self.assertEqual(self.own("ob-sessions.rename"), ["f2"])
        self.hk.scope(LAYOUT_SCOPE)
        self.assertEqual(self.own(LEFT), ["ctrl-b"])
        self.unchanged()

    def test_sessions_scope_lists_only_its_own_commands_until_show_all(self):
        """Sessions panel scope, Show all commands | only ob-sessions commands are listed; the button lists every command"""
        self.hk.scope(SESSIONS_SCOPE)
        st = self.hk.state()
        self.assertTrue(st["rows"] and all(a.startswith("ob-sessions.") for a in st["rows"]), st["rows"])
        self.hk.show_all()
        st = self.hk.state()
        self.assertEqual(st["shown"], st["total"])
        self.assertIn(LEFT, st["rows"])


class AllLayouts(HotkeysCase):
    def test_add_key_in_all_layouts(self):
        """All layouts scope, + then an unbound chord | one line added to "global" only; the chord runs the command"""
        self.hk.scope("global")
        self.hk.add_key(NEW_TAB, "ctrl-alt-y")
        after = self.edited(added=[entry("ctrl-alt-y", NEW_TAB)])
        self.assertIn(("ctrl-alt-y", NEW_TAB), section(after, "global"))
        self.assertEqual(self.own(NEW_TAB), ["ctrl-shift-t", "ctrl-alt-y"])
        self.assertEqual(self.footer(), "Saved: Ctrl + Alt + Y → New tab · All layouts")
        self.hk.close()
        self.assertEffect("ctrl-alt-y", {"tab+"})

    def test_key_in_all_layouts_that_the_vaultr_layout_uses(self):
        """All layouts scope, + then a chord the Vaultr layout uses | saved; the row says the layout's command wins; pressing it runs the layout's command"""
        self.hk.scope("global")
        self.hk.add_key(NEW_TAB, "ctrl-b")
        self.edited(added=[entry("ctrl-b", NEW_TAB)])
        self.assertEqual(self.own(NEW_TAB), ["ctrl-shift-t", "ctrl-b"])
        warns = [w["text"] for w in self.hk.row(NEW_TAB)["warns"]]
        self.assertIn("In the Vaultr layout Ctrl + B does Toggle left sidebar instead", warns)
        self.hk.close()
        self.assertEffect("ctrl-b", {"left"})


class InTerminals(HotkeysCase):
    def test_terminal_scope_key_works_only_while_a_terminal_has_focus(self):
        """In terminals scope, + then an unbound chord | one line added to "terminal"; runs with a terminal focused, not from the Sessions panel"""
        self.hk.scope("terminal")
        self.hk.add_key(LEFT, "ctrl-alt-y")
        after = self.edited(added=[entry("ctrl-alt-y", LEFT)])
        self.assertIn(("ctrl-alt-y", LEFT), section(after, "terminal"))
        self.assertEqual(self.own(LEFT), ["ctrl-alt-y"])
        self.hk.close()
        self.assertEffect("ctrl-alt-y", {"left"})
        self.sessions_focus()
        self.assertEqual(self.fx.of("ctrl-alt-y"), set(), "outside a terminal the key does nothing")

    def test_terminal_scope_key_wins_over_the_layout(self):
        """In terminals scope, + then a chord the layout uses | saved without a prompt; in a terminal it runs the new command, elsewhere the layout's"""
        self.hk.scope("terminal")
        self.hk.add_key(RIGHT, "ctrl-b")
        self.edited(added=[entry("ctrl-b", RIGHT)])
        over = self.hk.chip(LEFT, "ctrl-b")
        self.assertEqual((over["kind"], over["over"]), ("inherited", RIGHT))
        self.hk.close()
        self.assertEffect("ctrl-b", {"right"})
        self.sessions_focus()
        got = self.fx.of("ctrl-b")
        self.assertEqual(got, {"left"})
        self.undo(got)


class SessionsPanel(HotkeysCase):
    def test_panel_key_for_another_command_warns_and_moves_to_the_layout(self):
        """Sessions panel scope, a key for a command that is not the panel's, then Add to Vaultr layout | the row warns; the key works only in the panel; the button moves the line to the layout and it works everywhere"""
        self.hk.scope(SESSIONS_SCOPE)
        self.hk.show_all()
        self.hk.add_key(LEFT, "ctrl-alt-y")
        after = self.edited(added=[entry("ctrl-alt-y", LEFT)])
        self.assertIn(("ctrl-alt-y", LEFT), section(after, SESSIONS_SCOPE))
        warn = [w for w in self.hk.row(LEFT)["warns"] if w["button"]]
        self.assertEqual([(w["text"], w["button"]) for w in warn], [(WARN_PANEL, "Add to Vaultr layout")])
        self.hk.close()
        self.assertEffect("ctrl-alt-y", set(), "with a terminal focused the panel's key does nothing")
        self.sessions_focus()
        got = self.fx.of("ctrl-alt-y")
        self.assertEqual(got, {"left"})
        self.undo(got)
        self.hk.open()
        self.hk.scope(SESSIONS_SCOPE)
        self.hk.click(warn[0]["id"].replace("hk-w-", "hk-wm-"))
        self.hk.wait_idle()
        after = self.app.read_keys()
        self.assertNotIn(("ctrl-alt-y", LEFT), section(after, SESSIONS_SCOPE))
        rows = section(after, LAYOUT_SCOPE)
        self.assertEqual(rows[rows.index(("ctrl-b", LEFT)) + 1], ("ctrl-alt-y", LEFT), "the key lands after the command's other keys in the layout")
        self.assertFileEdit(self.before, after, added=[entry("ctrl-alt-y", LEFT)])
        self.assertEqual(self.footer(), "Moved Ctrl + Alt + Y (Toggle left sidebar) from Sessions panel (mod:ob-sessions) to Vaultr layout")
        self.hk.close()
        self.assertEffect("ctrl-alt-y", {"left"})

    def test_move_to_vaultr_layout_from_the_layout_scope(self):
        """Vaultr layout scope, a key that lives only in the Sessions panel, then Move to Vaultr layout | the row tags it; the button moves the line"""
        self.start_from(self.with_binding(SESSIONS_SCOPE, "ctrl-alt-y", LEFT))
        tagged = [w for w in self.hk.row(LEFT)["warns"] if w["button"]]
        self.assertEqual([(w["text"], w["button"]) for w in tagged], [("Ctrl + Alt + Y · only in Sessions panel", "Move to Vaultr layout")])
        self.hk.click(tagged[0]["id"].replace("hk-w-", "hk-wm-"))
        self.hk.wait_idle()
        after = self.app.read_keys()
        self.assertNotIn(("ctrl-alt-y", LEFT), section(after, SESSIONS_SCOPE))
        self.assertIn(("ctrl-alt-y", LEFT), section(after, LAYOUT_SCOPE))
        self.assertEqual(self.own(LEFT), ["ctrl-b", "ctrl-alt-y"])
        self.hk.close()
        self.assertEffect("ctrl-alt-y", {"left"})

    def test_panel_accepts_a_key_without_a_modifier(self):
        """Sessions panel scope, + then a plain letter | saved without the terminal warning (a panel key cannot take typing from terminals); it runs in the panel only"""
        self.hk.scope(SESSIONS_SCOPE)
        self.hk.show_all()
        st = self.hk.add_key(LEFT, "y")
        self.assertIsNone(st["banner"])
        self.edited(added=[entry("y", LEFT)])
        self.hk.close()
        self.sessions_focus()
        got = self.fx.of("y")
        self.assertEqual(got, {"left"})
        self.undo(got)
