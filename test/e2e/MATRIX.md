# Hotkeys Test Matrix

Every Hotkeys scenario covered by `test/e2e/` (driving the real app with injected keys and clicks) and `test/test_hotkeys_platform.py` (running the real Hotkeys tab under `node` with `platform` forced to `macos` and `linux`).

For every edit scenario, three checks run: exact `keys.json` line diff (plus valid JSON), live dialog state without reopening, and real app behaviour with the dialog closed (plus `keys()` parity and zero app errors / error files).

## Quick path (`quick_hotkeys.py`)

| Scenario | What is asserted | Test |
|---|---|---|
| + then an unbound chord | one line added after the command's other keys; the row shows it; both keys run the command | `quick_hotkeys.Capture.test_unbound_chord` |
| + then a chord another command has in this scope, then Reassign | the old command does not run and the dialog stays open; nothing is written until Reassign; then the chord runs the new command only | `quick_hotkeys.Capture.test_chord_bound_in_the_same_scope_asks_then_reassigns` |
| + then a chord All layouts uses (a Herdr key) | the Herdr command does not run and the dialog stays open; saved without a prompt; the Herdr row shows its key overridden; the chord runs the new command | `quick_hotkeys.Capture.test_chord_bound_in_another_scope_is_taken_for_this_one` |
| chords that open or close things (settings, switcher, palette, new tab, sidebars), pressed while a row waits | none runs its command; the dialog stays open; each press is answered | `quick_hotkeys.Capture.test_no_bound_chord_runs_while_a_row_waits` |
| a save (the app reloads keys.json), then + and a chord of this layout | the chord is asked about, not run: after a reload the app's own binding must not win over the waiting row | `quick_hotkeys.Capture.test_bound_chord_is_still_taken_after_keys_json_was_saved` |
| + then Escape; + then Backspace | Escape: nothing written, the dialog stays open. Backspace: every key of the row is removed and no longer runs the command | `quick_hotkeys.Capture.test_escape_cancels_and_backspace_clears` |
| x on a key, then Restore | removed: one line gone, the row offers Restore, the chord no longer runs the command; restored: the file is byte for byte what it was and the chord runs again | `quick_hotkeys.RemoveAndRestore.test_x_removes_a_key_and_restore_brings_it_back` |
| Restore when another command now holds the default chord | the chord returns to its default command; the footer names who lost it | `quick_hotkeys.RemoveAndRestore.test_restore_takes_the_default_back_from_another_command` |
| x on the dim (inherited) key of a Herdr command, from its row in the Vaultr layout | the dim key has an x; one line is added to the layout that gives the key to the program; the row shows the key turned off; the chord no longer runs the command; All layouts keeps its line | `quick_hotkeys.UnsetADefault.test_x_on_an_inherited_key_turns_it_off_here` |
| Turn on, on a key that was turned off | the file is byte for byte what it was; the row shows the dim key with its x again; the chord runs the command again | `quick_hotkeys.UnsetADefault.test_turn_on_puts_the_key_back` |
| All layouts scope, x on a Herdr default | its line leaves "global"; the app does not put it back (asked again after two more reloads of keys.json); the chord no longer runs the command | `quick_hotkeys.UnsetADefault.test_removing_a_herdr_default_under_all_layouts` |

## Operations: add, remove, restore (`full_hotkeys.py`)

| Scenario | What is asserted | Test |
|---|---|---|
| + then an unbound chord (letter) | one line added to the scope; the row shows the key; both keys run the command | `full_hotkeys.Add.test_add_unbound_chord` |
| + then a chord All layouts uses (a Herdr key) | saved without a prompt; the Herdr row shows its key struck through; the chord runs the new command, not the Herdr one | `full_hotkeys.Add.test_add_chord_of_another_scope_overrides_it_here` |
| + then a chord the row already has | nothing is written; the footer says so | `full_hotkeys.Add.test_add_same_chord_to_the_same_command` |
| + then a chord another command has in this scope, then Reassign | nothing written until Reassign; then the chord moves; it runs the new command only | `full_hotkeys.Add.test_conflict_prompt_reassign` |
| + then a taken chord, then Cancel | nothing written; the prompt goes; the chord still runs the old command | `full_hotkeys.Add.test_conflict_prompt_cancel` |
| x on a key | one line removed; the row loses the key and offers Restore; the chord no longer runs the command | `full_hotkeys.Remove.test_remove_key_with_x` |
| + then Backspace | every key of the row is removed from the scope; neither chord runs the command | `full_hotkeys.Remove.test_backspace_clears_every_key_of_the_row` |
| + then Escape | nothing written; the row stops waiting; the dialog stays open | `full_hotkeys.Remove.test_escape_cancels_the_capture` |
| + then the row's x (Cancel) | nothing written; the row stops waiting | `full_hotkeys.Remove.test_cancel_button_ends_the_capture` |
| Restore on a row whose Vaultr keys were cleared | the file is byte for byte what it was; the chords run the command again | `full_hotkeys.Restore.test_restore_default_after_clearing` |
| Restore when another command now holds the default chord | the chord returns to its default command and the footer names who lost it | `full_hotkeys.Restore.test_restore_takes_the_default_back_from_another_command` |
| Restore on a row with a key added to its defaults | the extra key is removed, the defaults stay | `full_hotkeys.Restore.test_restore_removes_an_extra_key` |

## Scopes: Vaultr layout, All layouts, In terminals, Sessions panel (`full_hotkeys_scopes.py`)

| Scenario | What is asserted | Test |
|---|---|---|
| scope picker, each scope picked with the pointer | the list shows that scope's own and inherited keys | `full_hotkeys_scopes.ScopePicker.test_scope_picker_switches_between_the_four_scopes` |
| Sessions panel scope, Show all commands | only ob-sessions commands are listed; the button lists every command | `full_hotkeys_scopes.ScopePicker.test_sessions_scope_lists_only_its_own_commands_until_show_all` |
| All layouts scope, + then an unbound chord | one line added to "global" only; the chord runs the command | `full_hotkeys_scopes.AllLayouts.test_add_key_in_all_layouts` |
| All layouts scope, + then a chord the Vaultr layout uses | saved; the row says the layout's command wins; pressing it runs the layout's command | `full_hotkeys_scopes.AllLayouts.test_key_in_all_layouts_that_the_vaultr_layout_uses` |
| In terminals scope, + then an unbound chord | one line added to "terminal"; runs with a terminal focused, not from the Sessions panel | `full_hotkeys_scopes.InTerminals.test_terminal_scope_key_works_only_while_a_terminal_has_focus` |
| In terminals scope, + then a chord the layout uses | saved without a prompt; in a terminal it runs the new command, elsewhere the layout's | `full_hotkeys_scopes.InTerminals.test_terminal_scope_key_wins_over_the_layout` |
| Sessions panel scope, a key for a command that is not the panel's, then Add to Vaultr layout | the row warns; the key works only in the panel; the button moves the line to the layout and it works everywhere | `full_hotkeys_scopes.SessionsPanel.test_panel_key_for_another_command_warns_and_moves_to_the_layout` |
| Vaultr layout scope, a key that lives only in the Sessions panel, then Move to Vaultr layout | the row tags it; the button moves the line | `full_hotkeys_scopes.SessionsPanel.test_move_to_vaultr_layout_from_the_layout_scope` |
| Sessions panel scope, + then a plain letter | saved without the terminal warning (a panel key cannot take typing from terminals); it runs in the panel only | `full_hotkeys_scopes.SessionsPanel.test_panel_accepts_a_key_without_a_modifier` |

## Key kinds & two-stroke chords (`full_hotkeys_chords.py`)

| Scenario | What is asserted | Test |
|---|---|---|
| key kind: digit | written as pressed; shown; works | `full_hotkeys_chords.KeyKinds.test_digit` |
| key kind: shifted symbol (Ctrl+Alt+Shift+9) | written as the symbol without shift ("ctrl-alt-("); shown; the same physical keys work | `full_hotkeys_chords.KeyKinds.test_shifted_symbol` |
| key kind: arrow | written by name; shown as an arrow; works | `full_hotkeys_chords.KeyKinds.test_arrow` |
| key kind: F-key without a modifier | allowed (no typing is lost); written; works | `full_hotkeys_chords.KeyKinds.test_f_key_alone` |
| key kind: Shift + F-key | allowed; written; works | `full_hotkeys_chords.KeyKinds.test_shift_f_key` |
| key kind: the platform key (Super here) | written as "cmd-…"; shown as Super on this platform; works | `full_hotkeys_chords.KeyKinds.test_platform_key` |
| key kind: Ctrl+Shift+= where All layouts binds "ctrl-+" | written "ctrl-+"; the Herdr row shows its key overridden; the layout's command runs, not zoom | `full_hotkeys_chords.KeyKinds.test_symbol_that_all_layouts_uses_in_another_spelling` |
| key kind: a plain letter, then Shift + letter | a warning names the key; the row keeps waiting; nothing is written; a real chord then saves | `full_hotkeys_chords.KeyKinds.test_key_without_a_strong_modifier_is_refused` |
| a chord of two strokes in keys.json | shown with both strokes; the app runs it; x removes exactly its line; then it no longer runs | `full_hotkeys_chords.TwoStrokes.test_two_stroke_chord_is_shown_and_removable` |
| + then the first stroke of an existing two-stroke chord | refused with the reason (it would make the longer chord wait or never run); nothing written | `full_hotkeys_chords.TwoStrokes.test_first_stroke_of_a_two_stroke_chord_is_refused_as_a_key` |

## Dialog controls, closing & capture safety (`full_hotkeys_dialog.py`)

| Scenario | What is asserted | Test |
|---|---|---|
| filter box, text typed | by words of the title; by a key spelled ctrl+b; no match shows nothing; the clear button lists all again | `full_hotkeys_dialog.View.test_filter_by_name_and_by_key` |
| All / Assigned / Unassigned | Assigned lists rows with a working key (own or inherited); Unassigned the rest; together they are All | `full_hotkeys_dialog.View.test_assigned_and_unassigned` |
| Layout sub-tab, Give back on Ctrl+B | the layout's line is removed; the key no longer runs the command (programs get it) | `full_hotkeys_dialog.View.test_layout_sub_tab_gives_a_plain_ctrl_key_back` |
| Layout sub-tab, Window buttons: Always | the choice is stored in shared ob.settings.windowButtons; keys.json untouched | `full_hotkeys_dialog.View.test_layout_sub_tab_window_buttons` |
| keys.json changed by hand while the dialog is open | the row shows the new key | `full_hotkeys_dialog.View.test_hand_edit_of_keys_json_shows_without_reopening` |
| keys.json that is not valid JSON | a banner says so; + does not start a capture; fixing the file turns editing back on | `full_hotkeys_dialog.View.test_broken_keys_json_turns_editing_off` |
| Escape with no row waiting | the dialog closes | `full_hotkeys_dialog.Closing.test_escape_closes_an_idle_dialog` |
| the dialog's x | the dialog closes; nothing written | `full_hotkeys_dialog.Closing.test_x_button_closes` |
| Escape, three times: while a row waits, on a conflict prompt, then idle | first ends the capture, then dismisses the prompt, then closes the dialog; nothing written | `full_hotkeys_dialog.Closing.test_escape_order_capture_then_prompt_then_dialog` |
| Escape with the scope menu open | the menu closes; the dialog and the scope stay | `full_hotkeys_dialog.Closing.test_escape_in_the_scope_menu_closes_only_the_menu` |
| the dialog's x while a row waits | nothing written; reopened, no row waits; chords run their commands | `full_hotkeys_dialog.Closing.test_closing_while_a_row_waits_leaves_no_capture_behind` |
| dialog open, no row waiting, a bound chord pressed | its command runs; the dialog stays open | `full_hotkeys_dialog.Safety.test_chords_run_normally_while_the_dialog_is_open_and_idle` |
| + on a second row while the first waits | only the second row waits; the key goes to it | `full_hotkeys_dialog.Safety.test_plus_on_another_row_moves_the_capture` |
| Layout sub-tab, or another scope, while a row waits | the capture ends; a chord then runs its command | `full_hotkeys_dialog.Safety.test_switching_sub_tab_or_scope_ends_the_capture` |
| every chord of the fixture (all four sections), pressed while a row waits | each is taken by the row (saved, asked about, or refused with a reason); no command runs; the dialog stays open | `full_hotkeys_dialog.Safety.test_no_bound_chord_runs_a_command_while_a_row_waits` |
| sidebar panel opened while a row waits for keys | capture keeps keyboard focus; plain letter warns and valid chord saves | `full_hotkeys_dialog.Safety.test_opening_a_sidebar_panel_does_not_steal_capture_focus` |
| clicking Filter while a row waits for keys | capture ends cleanly instead of staying stuck while typing | `full_hotkeys_dialog.Safety.test_focusing_filter_while_capturing_ends_capture` |

## Unsetting a default / inherited key (`full_hotkeys_unset.py`)

| Scenario | What is asserted | Test |
|---|---|---|
| the report: Vaultr layout, filter close | rows Close tab and Close pane show a dim key tagged global, each with an x that turns it off here | `full_hotkeys_unset.Unset.test_the_reported_screen` |
| x on the dim (inherited) key of a Herdr command, in the Vaultr layout | one line added to the layout that gives the key to the program; the row shows the key off, with Turn on; the chord no longer runs the command; All layouts keeps its line | `full_hotkeys_unset.Unset.test_x_on_an_inherited_key_turns_it_off_in_this_scope` |
| Turn on, on a key that was turned off | the file is byte for byte what it was; the row shows the dim key again; the chord runs the command again | `full_hotkeys_unset.Unset.test_turn_on_puts_an_off_key_back` |
| after turning a key off | the "Send the key to the program" row lists it as its own key, where x also turns it back on | `full_hotkeys_unset.Unset.test_turned_off_keys_are_not_listed_as_typing_commands` |
| Restore, on a Herdr command's row in the Vaultr layout | only offered when the row has a key of its own here; it removes that key and leaves the inherited one working | `full_hotkeys_unset.Unset.test_restore_on_the_row_does_not_touch_an_inherited_key` |
| All layouts scope, x on a Herdr default | its line leaves "global"; the app does not put it back (keys() after two more reloads); the chord no longer runs; + and the chord brings it back | `full_hotkeys_unset.Unset.test_removing_a_herdr_default_under_all_layouts` |
| x on a Vaultr default that shadows a Herdr key (Ctrl+Shift+B) | the line is removed; the Herdr command behind it takes the chord (the row says so); Restore puts the Vaultr key back | `full_hotkeys_unset.Unset.test_removing_a_vaultr_default_and_restoring_it` |
| a dim key another command already overrides here (struck through) | no x: it does not run, so there is nothing to turn off | `full_hotkeys_unset.Unset.test_an_overridden_inherited_key_has_no_x` |
| In terminals scope, x on a key inherited from the Vaultr layout | one line added to "terminal"; in a terminal the key no longer runs the command; elsewhere it still does | `full_hotkeys_unset.Unset.test_turn_off_in_terminals` |
| Sessions panel scope, x on an inherited key | one line added to the panel's section; with the panel focused the key no longer runs the command; in a terminal it still does | `full_hotkeys_unset.Unset.test_turn_off_in_the_sessions_panel` |

## macOS & cross-platform key naming below the UI (`test/test_hotkeys_platform.py`)

| Scenario | What is asserted | Test |
|---|---|---|
| capture writes cmd and shows the command symbol | ⌘+Y pressed for a row: keys.json gets "cmd-y", the row and the footer show ⌘, never Super. | `test_hotkeys_platform.PlatformKeyOnMacOS.test_capture_writes_cmd_and_shows_the_command_symbol` |
| capture chip names the held modifiers | While a row waits and ⌘ and ⇧ are held, the chip reads "⇧ + ⌘ + …". | `test_hotkeys_platform.PlatformKeyOnMacOS.test_capture_chip_names_the_held_modifiers` |
| warning for a key without a strong modifier | A plain letter is refused with the macOS names of the modifiers to hold. | `test_hotkeys_platform.PlatformKeyOnMacOS.test_warning_for_a_key_without_a_strong_modifier` |
| conflict with a cmd key in the same scope | ⌘+B for another row: the prompt names the command that has it, and nothing is written until Reassign. | `test_hotkeys_platform.PlatformKeyOnMacOS.test_conflict_with_a_cmd_key_in_the_same_scope` |
| conflict is found when the file says super | A file that spells the platform key "super" (or "win") still conflicts with a ⌘ press. | `test_hotkeys_platform.PlatformKeyOnMacOS.test_conflict_is_found_when_the_file_says_super` |
| inherited cmd key can be turned off from its row | The reported screen (Vaultr layout, Close tab with a dim ⌘W from All layouts): its x turns the key off here. | `test_hotkeys_platform.PlatformKeyOnMacOS.test_inherited_cmd_key_can_be_turned_off_from_its_row` |
| ctrl is shown as the control symbol | ⌃ is its own key on macOS: ⌃⌥Y is written "ctrl-alt-y" and shown with ⌃ and ⌥. | `test_hotkeys_platform.PlatformKeyOnMacOS.test_ctrl_is_shown_as_the_control_symbol` |
| platform key is super in labels and cmd in the file | see test body | `test_hotkeys_platform.PlatformKeyElsewhere.test_platform_key_is_super_in_labels_and_cmd_in_the_file` |
| warning names ctrl alt and super | see test body | `test_hotkeys_platform.PlatformKeyElsewhere.test_warning_names_ctrl_alt_and_super` |
| capture chip names the held modifiers | see test body | `test_hotkeys_platform.PlatformKeyElsewhere.test_capture_chip_names_the_held_modifiers` |
