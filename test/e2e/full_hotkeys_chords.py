"""Hotkeys, end to end: the kinds of keys a person can press, and chords of two strokes."""
from .harness import entry
from .hotkeys import HotkeysCase, LEFT, RIGHT, NEW_TAB, ZOOM_IN

PLAIN = "{} alone would stop typing it in terminals. Hold Ctrl, Alt or Super with it."


class KeyKinds(HotkeysCase):
    def bound(self, pressed, written, shown):
        """Press `pressed` for Toggle right sidebar: the file gets `written`, the row shows `shown`, the key works."""
        self.hk.add_key(RIGHT, pressed)
        self.edited(added=[entry(written, RIGHT)])
        self.assertEqual(self.hk.chip(RIGHT, written)["label"], shown)
        self.assertEqual(self.footer(), f"Saved: {shown} → Toggle right sidebar · Vaultr layout")
        self.hk.close()
        self.assertEffect(pressed, {"right"})

    def test_digit(self):
        """key kind: digit | written as pressed; shown; works"""
        self.bound("ctrl-alt-5", "ctrl-alt-5", "Ctrl + Alt + 5")

    def test_shifted_symbol(self):
        """key kind: shifted symbol (Ctrl+Alt+Shift+9) | written as the symbol without shift ("ctrl-alt-("); shown; the same physical keys work"""
        self.bound("ctrl-alt-shift-9", "ctrl-alt-(", "Ctrl + Alt + (")

    def test_arrow(self):
        """key kind: arrow | written by name; shown as an arrow; works"""
        self.bound("ctrl-alt-up", "ctrl-alt-up", "Ctrl + Alt + ↑")

    def test_f_key_alone(self):
        """key kind: F-key without a modifier | allowed (no typing is lost); written; works"""
        self.bound("f6", "f6", "F6")

    def test_shift_f_key(self):
        """key kind: Shift + F-key | allowed; written; works"""
        self.bound("shift-f6", "shift-f6", "Shift + F6")

    def test_platform_key(self):
        """key kind: the platform key (Super here) | written as "cmd-…"; shown as Super on this platform; works"""
        self.bound("cmd-y", "cmd-y", "Super + Y")

    def test_symbol_that_all_layouts_uses_in_another_spelling(self):
        """key kind: Ctrl+Shift+= where All layouts binds "ctrl-+" | written "ctrl-+"; the Herdr row shows its key overridden; the layout's command runs, not zoom"""
        self.hk.add_key(RIGHT, "ctrl-shift-=")
        self.edited(added=[entry("ctrl-+", RIGHT)])
        over = self.hk.chip(ZOOM_IN, "ctrl-+")
        self.assertEqual((over["kind"], over["over"]), ("inherited", RIGHT))
        self.hk.close()
        self.assertEffect("ctrl-shift-=", {"right"})

    def test_key_without_a_strong_modifier_is_refused(self):
        """key kind: a plain letter, then Shift + letter | a warning names the key; the row keeps waiting; nothing is written; a real chord then saves"""
        self.hk.add(RIGHT)
        self.hk.press("y")
        st = self.app.wait(lambda: (lambda s: s if s["banner"] else None)(self.hk.state()), "the warning")
        self.assertEqual(st["banner"], {"level": "warn", "text": PLAIN.format("Y")})
        self.assertEqual(st["capture"], RIGHT)
        self.hk.press("shift-y")
        self.app.wait(lambda: self.hk.state()["banner"]["text"] == PLAIN.format("Shift + Y"), "the warning for Shift + Y")
        self.unchanged()
        self.hk.press("ctrl-alt-y")
        st = self.hk.wait_idle()
        self.assertIsNone(st["banner"], "the warning goes once a key is saved")
        self.edited(added=[entry("ctrl-alt-y", RIGHT)])


class TwoStrokes(HotkeysCase):
    CHORD = "ctrl-alt-g ctrl-alt-y"

    def setUp(self):
        super().setUp()
        self.start_from(self.with_binding("global", self.CHORD, NEW_TAB))

    def press_both(self):
        before = self.fx.snapshot()
        self.app.key("ctrl-alt-g")
        self.app.key("ctrl-alt-y")
        self.app.wait(lambda: self.fx.diff(before, self.fx.snapshot()) or True, "", 1)
        import time
        time.sleep(0.5)
        return self.fx.diff(before, self.fx.snapshot())

    def test_two_stroke_chord_is_shown_and_removable(self):
        """a chord of two strokes in keys.json | shown with both strokes; the app runs it; x removes exactly its line; then it no longer runs"""
        self.hk.scope("global")
        chip = self.hk.chip(NEW_TAB, self.CHORD)
        self.assertEqual((chip["kind"], chip["label"]), ("own", "Ctrl + Alt + G, Ctrl + Alt + Y"))
        self.hk.close()
        got = self.press_both()
        self.assertEqual(got, {"tab+"})
        self.undo(got)
        self.hk.open()
        self.hk.scope("global")
        self.hk.remove(NEW_TAB, self.CHORD)
        self.edited(removed=[entry(self.CHORD, NEW_TAB)])
        self.hk.close()
        self.assertEqual(self.press_both(), set())

    def test_first_stroke_of_a_two_stroke_chord_is_refused_as_a_key(self):
        """+ then the first stroke of an existing two-stroke chord | refused with the reason (it would make the longer chord wait or never run); nothing written"""
        self.hk.add(LEFT)
        self.hk.press("ctrl-alt-g")
        st = self.app.wait(lambda: (lambda s: s if s["banner"] or s["capture"] is None else None)(self.hk.state()), "an answer to the key")
        self.assertEqual(st["banner"], {"level": "warn", "text": "Ctrl + Alt + G starts Ctrl + Alt + G, Ctrl + Alt + Y (New tab in all layouts). Pick another key, or remove that one first."})
        self.assertEqual(st["capture"], LEFT)
        self.assertTrue(self.hk.is_open())
        self.unchanged()
