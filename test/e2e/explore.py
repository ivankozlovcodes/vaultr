"""Seeded exploratory runner for Vaultr: clicks and types to break things, checks invariants after every step,
shrinks failing sequences, and writes findings incrementally so long unattended runs can stop and resume.

    VAULTR_E2E_DRIVER=<driver> python3 -m e2e.explore --duration 1800 --out /tmp/explore-run
    VAULTR_E2E_DRIVER=<driver> python3 -m e2e.explore --duration 1800 --out /tmp/explore-run --resume
    VAULTR_E2E_DRIVER=<driver> python3 -m e2e.explore --replay /tmp/explore-run/failures/seed-7/shrunk.json

Every action runs against the driver's isolated sandbox (`VAULTR_E2E_INSTANCE`, default `vaultr-e2e-explore`).
Nothing outside the sandbox and `--out` is touched.
"""
import os
import sys

# Allow running both as `python3 -m e2e.explore` (with PYTHONPATH=test) and `python3 test/e2e/explore.py`.
_TEST_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _TEST_DIR not in sys.path:
    sys.path.insert(0, _TEST_DIR)

import home_guard  # noqa: F401  (first: every run on a throwaway home)

import argparse
import json
import random
import re
import time

from e2e.harness import App, DriverError, Effects, LAYOUT_SCOPE, SESSIONS_SCOPE, fixture_keys, section
from e2e.hotkeys import (
    BUILT_IN, CLOSE_TAB, Hotkeys, LEFT, NEW_TAB, OFF, PALETTE, RIGHT, SCOPES, SPLIT_DOWN, SPLIT_RIGHT, SWITCHER, UNBOUND,
)

# Log lines from the app that signal a JS exception or runtime failure.
_ERR_RE = re.compile(
    r"(TypeError:|ReferenceError:|SyntaxError:|RangeError:|Uncaught|panicked at| failed: |\bERROR\b)"
)
# Known platform/sandbox log noise unrelated to Vaultr mods.
_NOISE_RE = re.compile(
    r"(MESA:|libEGL|Found no xinput|127\.0\.0\.1:9|update check|Failed to check for updates|a reload stranded script tasks)"
)

HOTKEY_ACTIONS = [LEFT, RIGHT, SWITCHER, PALETTE, SPLIT_RIGHT, SPLIT_DOWN, NEW_TAB, CLOSE_TAB, UNBOUND]
CAPTURE_CHORDS = [
    # Bound in layout:vaultr
    "ctrl-b", "ctrl-p", "ctrl-shift-p", "ctrl-shift-b", "ctrl-alt-k", "ctrl-,",
    # Bound in global
    "ctrl-shift-t", "ctrl-shift-w", "ctrl-shift-x", "ctrl-+",
    # Unbound / varied key kinds
    "ctrl-alt-y", "ctrl-alt-5", "ctrl-alt-up", "ctrl-alt-shift-9", "f6", "shift-f6", "cmd-y",
    # Control / refusal paths
    "y", "shift-y", "escape", "backspace",
]
FILTERS = ["", "close", "sidebar", "ctrl+b", "tab", "split", "zzqq"]
ASSIGNED_MODES = ["all", "assigned", "unassigned"]
SIDEBAR_VIEWS = [
    "ob-sessions", "ob-agents", "ob-outline", "ob-graph",
    "ob-search", "ob-bookmarks", "ob-quotas", "ob-props",
]
SWITCHER_QUERIES = ["", "e2e", "graph", ">zen", "sidebar", "zzqq"]


class Violation(Exception):
    def __init__(self, kind, detail, extra=None):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail
        self.extra = extra or {}


def new_js_errors(log_chunk):
    out = []
    for ln in log_chunk.splitlines():
        if _NOISE_RE.search(ln):
            continue
        if _ERR_RE.search(ln):
            out.append(ln.strip()[:300])
    return out


def parse_keys_sections(text):
    data = json.loads(text)
    out = {}
    for sec in data:
        pairs = section(text, sec)
        if pairs:
            out[sec] = dict(pairs)
    return out


def check_invariants(app, hk, log_mark, expect_open=None):
    """Check all required invariants after a step. Raises Violation on the first breach."""
    try:
        st = app.status()
    except Exception as e:
        raise Violation("app_dead", f"status failed: {e}") from e
    if st["errors"]:
        raise Violation("status_errors", f"app reported errors: {st['errors']}")
    if st["error_files"]:
        raise Violation("error_files", f"app wrote error files: {st['error_files']}")

    chunk = app.log_since(log_mark)
    js_errs = new_js_errors(chunk)
    if js_errs:
        raise Violation("js_exception", "; ".join(js_errs[:3]), {"lines": js_errs})

    ke = app.keys_error()
    if ke:
        raise Violation("keys_error", ke[:300])
    try:
        raw = app.read_keys()
        want = parse_keys_sections(raw)
    except Exception as e:
        raise Violation("keys_json_invalid", f"keys.json parse failed: {e}") from e

    is_open = "ob-settings" in st["overlays"]
    if expect_open is True and not is_open:
        raise Violation("dialog_closed", f"expected ob-settings open, overlays={st['overlays']}")

    if is_open:
        try:
            dlg = hk.wait_idle(timeout=6.0)
        except Exception as e:
            raise Violation("keys_sync_or_idle", f"dialog/app did not settle to keys.json: {e}") from e
        if dlg.get("parseError"):
            raise Violation("dialog_parse_error", f"valid keys.json reported parseError={dlg['parseError']}")
        if not dlg.get("editable"):
            raise Violation("dialog_not_editable", "valid keys.json but dialog is not editable")
        if dlg.get("section") == "hotkeys":
            scope = dlg.get("scope")
            file_sec = want.get(scope, {})
            # Spot-check visible rows against keys.json for the active scope.
            visible = dlg.get("rows") or []
            sample = [a for a in (LEFT, RIGHT, SWITCHER, CLOSE_TAB, NEW_TAB, UNBOUND) if a in visible]
            for action in sample[:4]:
                row = hk.state(action).get("row")
                if row is None:
                    continue
                dlg_own = sorted(c["chord"] for c in row["chips"] if c["kind"] == "own")
                file_own = sorted(ch for ch, act in file_sec.items() if act == action)
                if dlg_own != file_own:
                    raise Violation(
                        "dialog_file_mismatch",
                        f"scope={scope} action={action}: dialog own={dlg_own} != file own={file_own}",
                        {"scope": scope, "action": action, "dlg_own": dlg_own, "file_own": file_own},
                    )
        # Verify app live keys() match keys.json (already verified by wait_idle -> wait_applied,
        # re-check explicitly if wait_idle returned without error).
        live = hk.live()
        if live != want:
            diff = {s: sorted(set(want.get(s, {}).items()) ^ set(live.get(s, {}).items())) for s in set(want) | set(live)}
            diff = {s: d for s, d in diff.items() if d}
            raise Violation("live_keys_mismatch", f"keys() != keys.json: {diff}", {"diff": diff})


# ---------------------------------------------------------------- action planner & executor
def pick_hotkeys_step(rng, app, hk, is_open, dlg):
    """Choose one concrete, replayable Hotkeys action dict."""
    if not is_open:
        return {"op": "open_hotkeys", "via": rng.choice(["cmd", "key"])}

    # If a conflict prompt is up, frequently answer it (and occasionally do something else to test cleanup).
    if dlg.get("pending") and rng.random() < 0.7:
        return {"op": rng.choice(["conflict_reassign", "conflict_keep", "press_escape"])}

    # If a row is waiting for keys, press a chord most of the time, or test mid-capture disruption!
    if dlg.get("capture"):
        roll = rng.random()
        if roll < 0.68:
            return {"op": "capture_press", "chord": rng.choice(CAPTURE_CHORDS)}
        if roll < 0.80:
            return {"op": "capture_cancel_btn", "action": dlg["capture"]}
        if roll < 0.90:
            return {"op": "switch_scope", "scope": rng.choice(SCOPES)}
        return {"op": "switch_subtab", "subtab": "layout"}

    if dlg.get("section") == "layout":
        roll = rng.random()
        if roll < 0.55:
            return {"op": "switch_subtab", "subtab": "hotkeys"}
        if roll < 0.85:
            return {"op": "window_buttons", "choice": rng.choice(["auto", "always", "never"])}
        return {"op": "give_back_ctrl_b"}

    visible = dlg.get("rows") or []
    choices = [
        ("start_capture", 20),
        ("remove_chip", 15),
        ("restore_or_turn_on", 12),
        ("switch_scope", 12),
        ("set_filter", 12),
        ("set_assigned", 8),
        ("switch_subtab", 6),
        ("rapid_burst", 10),
        ("close_hotkeys", 8),
        ("hand_edit", 5),
        ("show_all_toggle", 4),
    ]
    total = sum(w for _, w in choices)
    pick = rng.uniform(0, total)
    op = choices[0][0]
    for name, w in choices:
        pick -= w
        if pick <= 0:
            op = name
            break

    if op == "start_capture":
        pool = [a for a in HOTKEY_ACTIONS if a in visible] or visible[:8]
        if not pool:
            return {"op": "set_filter", "text": ""}
        return {"op": "start_capture", "action": rng.choice(pool)}
    if op == "remove_chip":
        pool = [a for a in HOTKEY_ACTIONS if a in visible] or visible[:8]
        if not pool:
            return {"op": "set_filter", "text": ""}
        return {"op": "remove_chip", "action": rng.choice(pool), "prefer_inherited": rng.random() < 0.45}
    if op == "restore_or_turn_on":
        pool = [a for a in HOTKEY_ACTIONS if a in visible] or visible[:8]
        if not pool:
            return {"op": "set_filter", "text": ""}
        return {"op": "restore_or_turn_on", "action": rng.choice(pool)}
    if op == "switch_scope":
        return {"op": "switch_scope", "scope": rng.choice(SCOPES)}
    if op == "set_filter":
        return {"op": "set_filter", "text": rng.choice(FILTERS)}
    if op == "set_assigned":
        return {"op": "set_assigned", "mode": rng.choice(ASSIGNED_MODES)}
    if op == "switch_subtab":
        return {"op": "switch_subtab", "subtab": "layout"}
    if op == "rapid_burst":
        pool = [a for a in (LEFT, RIGHT, SWITCHER, SPLIT_DOWN, UNBOUND) if a in visible] or visible[:4]
        if not pool:
            return {"op": "set_filter", "text": ""}
        return {
            "op": "rapid_burst",
            "action1": rng.choice(pool),
            "action2": rng.choice(pool),
            "chord": rng.choice(["ctrl-alt-y", "ctrl-b", "ctrl-p", "ctrl-shift-t", "escape"]),
            "follow": rng.choice(["cancel", "switch_capture", "scope", "escape2"]),
        }
    if op == "close_hotkeys":
        return {"op": "close_hotkeys", "via": rng.choice(["x", "escape"])}
    if op == "hand_edit":
        return {"op": "hand_edit", "chord": rng.choice(["ctrl-alt-u", "ctrl-alt-j"]), "action": rng.choice([LEFT, RIGHT, UNBOUND])}
    return {"op": "show_all_toggle"}


def pick_panel_step(rng, is_open):
    """Choose a real action on other Vaultr panels, tabs, layout, or window sizing."""
    ops = [
        "toggle_sidebar", "open_view", "switcher_probe", "tab_cycle",
        "pane_split_close", "zoom_cycle", "layout_bounce", "resize_divider",
    ]
    if is_open:
        # Mid-dialog disruptions!
        op = rng.choice(["toggle_sidebar", "open_view", "zoom_cycle", "layout_bounce", "resize_divider"])
    else:
        op = rng.choice(ops)

    if op == "toggle_sidebar":
        return {"op": "toggle_sidebar", "side": rng.choice(["ob-left", "ob-right"])}
    if op == "open_view":
        return {"op": "open_view", "view": rng.choice(SIDEBAR_VIEWS)}
    if op == "switcher_probe":
        return {"op": "switcher_probe", "query": rng.choice(SWITCHER_QUERIES), "cycle": rng.randint(0, 2)}
    if op == "tab_cycle":
        return {"op": "tab_cycle", "kind": rng.choice(["new", "next", "close_extra"])}
    if op == "pane_split_close":
        return {"op": "pane_split_close", "direction": rng.choice(["right", "down"])}
    if op == "zoom_cycle":
        return {"op": "zoom_cycle", "dir": rng.choice(["in", "out", "reset"])}
    if op == "layout_bounce":
        return {"op": "layout_bounce"}
    return {"op": "resize_divider", "dx": rng.choice([-60, 60, -40, 40])}


def run_step(app, fx, hk, step):
    """Execute one concrete step dict. Returns expect_open hint (True/False/None)."""
    op = step["op"]
    is_open = hk.is_open()

    if op == "open_hotkeys":
        if not is_open:
            if step.get("via") == "key" and not app.overlays():
                app.key("ctrl-alt-k")
                try:
                    app.wait(lambda: hk.is_open(), "settings via ctrl-alt-k", 4.0)
                    app.wait(lambda: hk.state().get("editable"), "hotkeys editable", 5.0)
                    app.arm("ob-settings")
                except AssertionError:
                    # ctrl-alt-k may have been edited/removed earlier in the seed; fall back to command.
                    hk.open()
            else:
                hk.open()
        return True

    if op == "close_hotkeys":
        if is_open:
            if step.get("via") == "escape":
                hk.press("escape")
                time.sleep(0.25)
                if hk.is_open():
                    # Escape may have cancelled capture/pending first; check still valid.
                    return True
            else:
                hk.close()
        return False

    if op == "start_capture":
        if not is_open:
            return None
        dlg = hk.state()
        if dlg.get("section") != "hotkeys" or step["action"] not in (dlg.get("rows") or []):
            return True
        hk.add(step["action"])
        return True

    if op == "capture_press":
        if not is_open:
            return None
        dlg = hk.state()
        if not dlg.get("capture"):
            return True
        chord = step["chord"]
        before = fx.snapshot()
        hk.press(chord)
        time.sleep(0.22)
        after = fx.snapshot()
        did = fx.diff(before, after)
        if did:
            raise Violation(
                "capture_leaked_command",
                f"pressing {chord} while capturing {dlg['capture']} ran {sorted(did)}",
                {"chord": chord, "capture": dlg["capture"], "effects": sorted(did)},
            )
        if not hk.is_open():
            raise Violation(
                "capture_closed_dialog",
                f"pressing {chord} while capturing {dlg['capture']} closed Settings (overlays={after['overlays']})",
                {"chord": chord, "capture": dlg["capture"], "overlays": after["overlays"]},
            )
        try:
            app.wait(lambda: (lambda s: s["capture"] is None or bool(s["banner"]))(hk.state()),
                     f"{chord} to be handled while capturing", 4.0)
        except AssertionError as e:
            raise Violation("capture_ignored_chord", f"{chord} while capturing {dlg['capture']}: {e}") from e
        hk.wait_idle(6.0)
        return True

    if op == "capture_cancel_btn":
        if not is_open:
            return None
        dlg = hk.state()
        if dlg.get("capture") == step["action"] and hk.where(f"hk-cancel-{step['action']}"):
            hk.click(f"hk-cancel-{step['action']}")
            app.wait(lambda: hk.state()["capture"] is None, "capture cancel button", 4.0)
        return True

    if op == "conflict_reassign":
        if is_open and hk.state().get("pending"):
            act = hk.state()["pending"]["action"]
            hk.reassign(act)
        return True

    if op == "conflict_keep":
        if is_open and hk.state().get("pending"):
            act = hk.state()["pending"]["action"]
            hk.keep(act)
        return True

    if op == "press_escape":
        if is_open:
            hk.press("escape")
            time.sleep(0.2)
        return None

    if op == "remove_chip":
        if not is_open:
            return None
        dlg = hk.state()
        if dlg.get("section") != "hotkeys" or step["action"] not in (dlg.get("rows") or []):
            return True
        row = hk.state(step["action"]).get("row")
        if not row:
            return True
        rem = [c for c in row["chips"] if c["removable"]]
        if not rem:
            return True
        if step.get("prefer_inherited"):
            inh = [c for c in rem if c["kind"] == "inherited"]
            chip = inh[0] if inh else rem[0]
        else:
            chip = rem[0]
        hk.remove(step["action"], chip["chord"])
        return True

    if op == "restore_or_turn_on":
        if not is_open:
            return None
        dlg = hk.state()
        if dlg.get("section") != "hotkeys" or step["action"] not in (dlg.get("rows") or []):
            return True
        row = hk.state(step["action"]).get("row")
        if not row:
            return True
        turn_on = [w for w in row.get("warns", []) if w.get("button") == "Turn on"]
        if turn_on:
            hk.click(turn_on[0]["id"].replace("hk-w-", "hk-on-"))
            hk.wait_idle(6.0)
            return True
        if row.get("restore"):
            hk.restore(step["action"])
        return True

    if op == "switch_scope":
        if is_open and hk.state().get("section") == "hotkeys":
            hk.scope(step["scope"])
        return True

    if op == "set_filter":
        if is_open and hk.state().get("section") == "hotkeys":
            hk.filter(step["text"])
        return True

    if op == "set_assigned":
        if is_open and hk.state().get("section") == "hotkeys":
            hk.assigned(step["mode"])
        return True

    if op == "switch_subtab":
        if is_open:
            hk.subtab(step["subtab"])
        return True

    if op == "window_buttons":
        if is_open and hk.state().get("section") == "layout":
            hk.click(f"wb-{step['choice']}")
            time.sleep(0.15)
        return True

    if op == "give_back_ctrl_b":
        if is_open and hk.state().get("section") == "layout" and hk.where("lt-give-ctrl-b"):
            hk.click("lt-give-ctrl-b")
            hk.wait_idle(6.0)
        return True

    if op == "show_all_toggle":
        if is_open and hk.state().get("scope") == SESSIONS_SCOPE and hk.where("hk-showall"):
            hk.click("hk-showall")
            time.sleep(0.15)
        return True

    if op == "rapid_burst":
        if not is_open or hk.state().get("section") != "hotkeys":
            return True
        rows = hk.state().get("rows") or []
        a1, a2 = step["action1"], step["action2"]
        if a1 not in rows:
            return True
        before = fx.snapshot()
        hk.add(a1)
        hk.press(step["chord"])
        follow = step["follow"]
        if follow == "switch_capture" and a2 in rows and a2 != a1:
            app.do(f"ob-settings.capture:{a2}")
            hk.press("escape")
        elif follow == "scope":
            app.do("ob-settings.scope:global")
            app.do(f"ob-settings.scope:{LAYOUT_SCOPE}")
        elif follow == "escape2":
            hk.press("escape")
            hk.press("escape")
        else:
            app.do("ob-settings.cancel")
        time.sleep(0.25)
        after = fx.snapshot()
        did = fx.diff(before, after)
        leaked = did - ({"settings"} if follow == "escape2" else set())
        if leaked:
            raise Violation("burst_leaked_command", f"rapid burst ({step}) ran {sorted(leaked)}", {"step": step, "effects": sorted(leaked)})
        if hk.is_open():
            hk.wait_idle(8.0)
        return None

    if op == "hand_edit":
        raw = app.read_keys()
        data = json.loads(raw)
        sec = data.setdefault(LAYOUT_SCOPE, {})
        ch = step["chord"]
        if ch in sec:
            del sec[ch]
        else:
            sec[ch] = step["action"]
        app.write_keys(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        time.sleep(0.35)
        if hk.is_open():
            hk.wait_idle(8.0)
        return None

    # ---- Other panels / window actions ----
    if op == "toggle_sidebar":
        app.do("layout.toggle", "--id", step["side"])
        time.sleep(0.15)
        return None

    if op == "open_view":
        app.do(f"ob-tabs.open:{step['view']}")
        time.sleep(0.2)
        return None

    if op == "switcher_probe":
        if app.overlays():
            app.close_overlays()
        app.do("ob-tabs.switcher:go")
        app.wait(lambda: "ob-switcher" in app.overlays(), "switcher to open", 4.0)
        if step["query"]:
            app.type(step["query"])
            time.sleep(0.15)
        for _ in range(step["cycle"]):
            app.key("tab")
            time.sleep(0.1)
        app.key("escape")
        app.wait(lambda: "ob-switcher" not in app.overlays(), "switcher to close", 4.0)
        return False

    if op == "tab_cycle":
        kind = step["kind"]
        tabs = app.tabs()
        if kind == "new" and len(tabs) < 4:
            app.do("tab.new", "--folder", "/tmp")
            time.sleep(0.2)
        elif kind == "next" and len(tabs) > 1:
            app.do("tab.next")
            time.sleep(0.15)
        elif kind == "close_extra" and len(tabs) > 1:
            app.do("tab.close", "--id", tabs[-1]["id"])
            time.sleep(0.2)
        return None

    if op == "pane_split_close":
        tabs = app.tabs()
        panes = sum(len(t.get("terminals") or []) for t in tabs)
        if panes < 3 and not app.overlays():
            app.do("pane.split", "--direction", step["direction"])
            time.sleep(0.2)
        elif panes > 1:
            app.fresh_space()
        return None

    if op == "zoom_cycle":
        d = step["dir"]
        if d == "in":
            app.do("app.zoom_in")
        elif d == "out":
            app.do("app.zoom_out")
        else:
            app.do("app.zoom_reset")
        time.sleep(0.15)
        return None

    if op == "layout_bounce":
        app.do("layout.switch", "--name", "main")
        time.sleep(0.25)
        app.do("layout.switch", "--name", "vaultr")
        time.sleep(0.35)
        if hk.is_open():
            app.arm("ob-settings")
        return None

    if op == "resize_divider":
        # Drag near the right sidebar divider (around x=960, y=400 on a 1280x820 window).
        dx = step["dx"]
        app.run("drag", 960, 400, 960 + dx, 400, check=False)
        time.sleep(0.15)
        app.run("drag", 960 + dx, 400, 960, 400, check=False)
        time.sleep(0.15)
        return None

    raise ValueError(f"unknown op: {op}")


# ---------------------------------------------------------------- replay & shrink
def replay_steps(app, fx, hk, steps):
    """Reset the sandbox and replay concrete `steps`. Returns Violation or None."""
    app.reset()
    for idx, step in enumerate(steps):
        mark = app.log_mark()
        try:
            expect_open = run_step(app, fx, hk, step)
            check_invariants(app, hk, mark, expect_open=expect_open)
        except Violation as v:
            v.extra["step_index"] = idx
            v.extra["step"] = step
            return v
        except Exception as e:
            return Violation("step_exception", f"step {idx} ({step.get('op')}): {e}", {"step_index": idx, "step": step})
    return None


def shrink_steps(app, fx, hk, steps, target_kind, budget_s):
    """Delta-debugging shrinker: returns the shortest subsequence that reproduces `target_kind`."""
    deadline = time.monotonic() + budget_s
    best = list(steps)

    # First verify the raw prefix reproduces at all (flaky vs deterministic).
    v0 = replay_steps(app, fx, hk, best)
    if v0 is None:
        return best, False

    # Binary chunk removal, then single-step pruning.
    n = 2
    while len(best) > 1 and time.monotonic() < deadline:
        chunk = max(1, len(best) // n)
        reduced = False
        for i in range(0, len(best), chunk):
            if time.monotonic() >= deadline:
                break
            cand = best[:i] + best[i + chunk:]
            if not cand:
                continue
            v = replay_steps(app, fx, hk, cand)
            if v is not None and v.kind == target_kind:
                best = cand[: (v.extra.get("step_index", len(cand) - 1) + 1)]
                n = max(2, n - 1)
                reduced = True
                break
        if not reduced:
            if n >= len(best):
                break
            n = min(len(best), n * 2)
    return best, True


# ---------------------------------------------------------------- persistence & main loop
def load_state(out_dir):
    p = os.path.join(out_dir, "state.json")
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {"completed_seeds": [], "next_seed": 1, "total_steps": 0, "findings": 0}


def save_state(out_dir, st):
    p = os.path.join(out_dir, "state.json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2)
    os.replace(tmp, p)


def record_finding(out_dir, finding):
    jl = os.path.join(out_dir, "findings.jsonl")
    with open(jl, "a", encoding="utf-8") as f:
        f.write(json.dumps(finding, ensure_ascii=False) + "\n")
    md = os.path.join(out_dir, "findings.md")
    fresh = not os.path.isfile(md)
    with open(md, "a", encoding="utf-8") as f:
        if fresh:
            f.write("# Exploratory Runner Findings\n\n")
        f.write(f"## Seed {finding['seed']} — `{finding['kind']}`\n\n")
        f.write(f"- **Detail:** {finding['detail']}\n")
        f.write(f"- **Raw steps:** {finding['raw_len']} -> **Shrunk steps:** {finding['shrunk_len']} (reproduced={finding['reproduced']})\n")
        f.write(f"- **Artifacts:** `{finding['dir']}`\n")
        f.write("```json\n" + json.dumps(finding["shrunk"], indent=2) + "\n```\n\n")


def run_seed(app, fx, hk, seed, max_steps, mode, deadline):
    rng = random.Random(seed)
    app.reset()
    hk.open()
    history = [{"op": "open_hotkeys", "via": "cmd"}]
    for _ in range(max_steps):
        if time.monotonic() >= deadline:
            break
        is_open = hk.is_open()
        dlg = hk.state() if is_open else {}
        if mode == "hotkeys":
            use_panel = False
        elif mode == "panels":
            use_panel = rng.random() < 0.7
        else:
            # Mixed: odd seeds Hotkeys-heavy (15% panels), even seeds balanced (40% panels).
            use_panel = rng.random() < (0.15 if seed % 2 == 1 else 0.40)

        step = pick_panel_step(rng, is_open) if use_panel else pick_hotkeys_step(rng, app, hk, is_open, dlg)
        history.append(step)
        mark = app.log_mark()
        try:
            expect_open = run_step(app, fx, hk, step)
            check_invariants(app, hk, mark, expect_open=expect_open)
        except Violation as v:
            return history, v
        except Exception as e:
            return history, Violation("step_exception", f"{step.get('op')}: {e}", {"step": step})
    # Final parity check even if the last step closed the Settings dialog.
    if not hk.is_open():
        mark = app.log_mark()
        try:
            hk.open()
            check_invariants(app, hk, mark, expect_open=True)
        except Violation as v:
            return history, v
    return history, None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Seeded exploratory UI runner for Vaultr.")
    ap.add_argument("--duration", type=float, default=300.0, help="Time budget in seconds (default 300).")
    ap.add_argument("--start-seed", type=int, default=1, help="First seed to run when not resuming.")
    ap.add_argument("--steps", type=int, default=35, help="Max actions per seed (default 35).")
    ap.add_argument("--mode", choices=("hotkeys", "panels", "mixed"), default="mixed")
    ap.add_argument("--out", required=True, help="Output directory for state, findings and failure evidence.")
    ap.add_argument("--resume", action="store_true", help="Resume from state.json in --out.")
    ap.add_argument("--shrink-budget", type=float, default=90.0, help="Max seconds spent shrinking one failure.")
    ap.add_argument("--replay", help="Replay a saved steps JSON file and exit 0 (clean) or 1 (violation).")
    args = ap.parse_args(argv)

    os.environ.setdefault("VAULTR_E2E_INSTANCE", "vaultr-e2e-explore")
    os.makedirs(args.out, exist_ok=True)
    app = App()
    app.artifacts = os.path.join(args.out, "failures")
    os.makedirs(app.artifacts, exist_ok=True)
    app.start()
    fx = Effects(app)
    hk = Hotkeys(app)

    try:
        if args.replay:
            with open(args.replay, encoding="utf-8") as f:
                steps = json.load(f)
            v = replay_steps(app, fx, hk, steps)
            if v is None:
                print("REPLAY OK (no invariant violation)")
                return 0
            print(f"REPLAY VIOLATION: {v}")
            return 1

        st = load_state(args.out) if args.resume else {"completed_seeds": [], "next_seed": args.start_seed, "total_steps": 0, "findings": 0}
        if not args.resume:
            st["next_seed"] = args.start_seed
            save_state(args.out, st)

        deadline = time.monotonic() + args.duration
        seed = max(st["next_seed"], args.start_seed) if args.resume else args.start_seed
        done_set = set(st["completed_seeds"])

        while time.monotonic() < deadline:
            while seed in done_set:
                seed += 1
            t0 = time.monotonic()
            try:
                history, viol = run_seed(app, fx, hk, seed, args.steps, args.mode, deadline)
            except DriverError as e:
                history, viol = [], Violation("driver_error", str(e))

            st["total_steps"] += len(history)
            elapsed = time.monotonic() - t0
            if viol is None:
                print(f"[explore] seed={seed} OK ({len(history)} steps, {elapsed:.1f}s)", flush=True)
            else:
                fdir = os.path.join(args.out, "failures", f"seed-{seed}")
                os.makedirs(fdir, exist_ok=True)
                app.shot(os.path.join(fdir, "shot.png"))
                try:
                    with open(os.path.join(fdir, "keys.json"), "w", encoding="utf-8") as fh:
                        fh.write(app.read_keys())
                except OSError:
                    pass
                try:
                    with open(os.path.join(fdir, "status.json"), "w", encoding="utf-8") as fh:
                        json.dump(app.json("status"), fh, indent=2)
                except Exception:
                    pass
                try:
                    with open(os.path.join(fdir, "app.log"), "w", encoding="utf-8") as fh:
                        fh.write(app.log_text()[-30000:])
                except Exception:
                    pass
                with open(os.path.join(fdir, "raw.json"), "w", encoding="utf-8") as fh:
                    json.dump(history, fh, indent=2)
                with open(os.path.join(fdir, "violation.json"), "w", encoding="utf-8") as fh:
                    json.dump({"seed": seed, "kind": viol.kind, "detail": viol.detail, "extra": viol.extra}, fh, indent=2)

                # If the app died, restart it before shrinking/continuing.
                if viol.kind in ("app_dead", "driver_error"):
                    app.stop()
                    app.start()

                rem_budget = args.shrink_budget
                shrunk, repro = shrink_steps(app, fx, hk, history, viol.kind, rem_budget) if history else ([], False)
                with open(os.path.join(fdir, "shrunk.json"), "w", encoding="utf-8") as fh:
                    json.dump(shrunk, fh, indent=2)

                finding = {
                    "seed": seed, "kind": viol.kind, "detail": viol.detail,
                    "raw_len": len(history), "shrunk_len": len(shrunk),
                    "reproduced": repro, "dir": fdir, "shrunk": shrunk,
                }
                record_finding(args.out, finding)
                st["findings"] += 1
                print(
                    f"[explore] seed={seed} VIOLATION {viol.kind}: {viol.detail} "
                    f"(shrunk {len(history)}->{len(shrunk)}, repro={repro})",
                    flush=True,
                )
                # Ensure clean sandbox after failure.
                try:
                    app.reset()
                except Exception:
                    app.stop()
                    app.start()

            done_set.add(seed)
            st["completed_seeds"] = sorted(done_set)
            st["next_seed"] = seed + 1
            save_state(args.out, st)
            seed += 1

        print(
            f"[explore] done: seeds={len(st['completed_seeds'])} total_steps={st['total_steps']} "
            f"findings={st['findings']} out={args.out}",
            flush=True,
        )
        return 0
    finally:
        app.stop()


if __name__ == "__main__":
    raise SystemExit(main())
