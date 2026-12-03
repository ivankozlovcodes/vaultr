"""Deterministic feedback bundle replay harness for end-to-end panel verification.

Loads a captured Vaultr feedback bundle (`feedback.md`, `ui-tree.json`, optional `screenshot.png`),
seeds sanitized panel payloads into a sandboxed Herdr app via `<mod>.seed:<file>` hooks, opens the
target panels, collects `<mod>.state` snapshots, checks `status` for errors, and optionally saves a
rendered screenshot for visual verification.

CLI usage:
    VAULTR_E2E_DRIVER=herdr-xvfb VAULTR_E2E_START_ARGS=--headless PYTHONPATH=test \
        python3 -m e2e.replay --bundle <dir> --panel ob-quotas --out /tmp/after.png
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from .harness import App

SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.json$")

# Panels that expose a read-only `<mod>.state` hook and live in a layout stack.
STATE_PANELS = {
    "ob-sessions",
    "ob-search",
    "ob-bookmarks",
    "ob-agents",
    "ob-recent",
    "ob-quotas",
    "ob-props",
    "ob-graph",
    "ob-outline",
}


def load_bundle(bundle_dir):
    """Read a feedback bundle directory into a structured dict."""
    root = Path(bundle_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"bundle directory not found: {root}")
    fb_path = root / "feedback.md"
    tree_path = root / "ui-tree.json"
    diag_path = root / "diagnostics.log"
    shot_path = root / "screenshot.png"
    ui_tree = {}
    if tree_path.is_file():
        with open(tree_path, encoding="utf-8") as f:
            ui_tree = json.load(f)
    return {
        "dir": str(root),
        "feedback_md": fb_path.read_text(encoding="utf-8") if fb_path.is_file() else "",
        "ui_tree": ui_tree if isinstance(ui_tree, dict) else {},
        "diagnostics": diag_path.read_text(encoding="utf-8", errors="replace") if diag_path.is_file() else "",
        "screenshot": str(shot_path) if shot_path.is_file() else None,
    }


def infer_active_panels(ui_tree):
    """Return layout block ids marked effectiveShown in ui-tree.json's layoutTree."""
    out = []
    seen = set()

    def walk(node):
        if not isinstance(node, dict):
            return
        if node.get("type") == "block" and node.get("effectiveShown"):
            mod = node.get("mod") or node.get("id")
            if isinstance(mod, str) and mod.startswith("ob-") and mod not in seen:
                seen.add(mod)
                out.append(mod)
        for key in ("children", "floating"):
            for child in node.get(key) or []:
                walk(child)

    walk((ui_tree or {}).get("layoutTree"))
    return out


def extract_quotas_payload(ui_tree):
    """Return sanitized quotas map from ui-tree.json panelPayloads (or None)."""
    payloads = (ui_tree or {}).get("panelPayloads")
    if isinstance(payloads, dict) and isinstance(payloads.get("quotas"), dict):
        return payloads["quotas"]
    return None


def normalize_quotas_for_sandbox(raw_quotas, now_ms=None, preferred_machine=None):
    """Stamp fresh timestamps and ensure a `local` entry exists so an isolated sandbox renders
    the captured quotas immediately without overwriting them on TTL expiry."""
    if not isinstance(raw_quotas, dict) or not raw_quotas:
        return None
    stamp = int(now_ms if now_ms is not None else time.time() * 1000)
    out = {}
    for mkey, entry in raw_quotas.items():
        if not isinstance(entry, dict):
            continue
        cloned = json.loads(json.dumps(entry))
        cloned["at"] = stamp
        out[str(mkey)] = cloned
    if not out:
        return None
    if "local" not in out:
        pick = None
        if preferred_machine and str(preferred_machine) in out:
            pick = out[str(preferred_machine)]
        else:
            for entry in out.values():
                if entry.get("items"):
                    pick = entry
                    break
            if pick is None:
                pick = next(iter(out.values()))
        out["local"] = json.loads(json.dumps(pick))
    return out


def write_replay_fixture(app_home, filename, payload):
    """Write a JSON fixture under <app_home>/data/replay/<filename>."""
    if not SAFE_FILENAME_RE.match(str(filename or "")):
        raise ValueError(f"unsafe replay filename: {filename!r}")
    replay_dir = Path(app_home) / "data" / "replay"
    replay_dir.mkdir(parents=True, exist_ok=True)
    target = replay_dir / filename
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return str(target)


def _focused_machine(ui_tree):
    focused = (ui_tree or {}).get("focused") or {}
    term = focused.get("terminal")
    if isinstance(term, str) and "/" in term:
        return term.split("/", 1)[0]
    return None


def replay_bundle(
    app,
    bundle_dir=None,
    *,
    panels=None,
    quotas_override=None,
    panel_seeds=None,
    shot_path=None,
    settle=0.35,
):
    """Replay a feedback bundle (or direct fixture seeds) into a running sandbox `App`."""
    bundle = load_bundle(bundle_dir) if bundle_dir else {"dir": None, "ui_tree": {}, "screenshot": None}
    ui_tree = bundle["ui_tree"]

    target_panels = list(panels) if panels else [p for p in infer_active_panels(ui_tree) if p in STATE_PANELS]
    if not target_panels:
        target_panels = ["ob-quotas"]

    # Open and mount each target stack panel sequentially so Herdr starts its mod copy.
    for panel in target_panels:
        if panel not in ("ob-status", "ob-pane"):
            app.do(f"ob-tabs.open:{panel}")
            time.sleep(0.18)
    time.sleep(settle)

    raw_quotas = quotas_override if quotas_override is not None else extract_quotas_payload(ui_tree)
    seeded = []
    if raw_quotas:
        norm_quotas = normalize_quotas_for_sandbox(raw_quotas, preferred_machine=_focused_machine(ui_tree))
        if norm_quotas:
            app.do("ob-tabs.open:ob-quotas")
            time.sleep(0.18)
            write_replay_fixture(app.home, "quotas.json", norm_quotas)
            app.hook("ob-quotas.seed:quotas", "ob-quotas: seeded quotas", timeout=8.0)
            seeded.append("ob-quotas")

    for mod, payload in (panel_seeds or {}).items():
        if not isinstance(mod, str) or not mod.startswith("ob-"):
            continue
        stem = mod.replace(".", "-")
        fname = f"{stem}.json"
        app.do(f"ob-tabs.open:{mod}")
        time.sleep(0.18)
        write_replay_fixture(app.home, fname, payload)
        app.hook(f"{mod}.seed:{stem}", f"{mod}: seeded {stem}", timeout=8.0)
        seeded.append(mod)

    if seeded:
        time.sleep(settle)

    states = {}
    for panel in target_panels:
        if panel not in ("ob-status", "ob-pane"):
            app.do(f"ob-tabs.open:{panel}")
            time.sleep(0.15)
        raw = app.hook(f"{panel}.state", f"{panel}: state ", timeout=8.0)
        states[panel] = json.loads(raw)

    # Re-open the first requested panel on top before snapshotting so the screenshot shows it.
    if target_panels and target_panels[0] not in ("ob-status", "ob-pane"):
        app.do(f"ob-tabs.open:{target_panels[0]}")
        time.sleep(0.25)

    saved_shot = None
    if shot_path:
        Path(shot_path).parent.mkdir(parents=True, exist_ok=True)
        app.shot(shot_path)
        if os.path.isfile(shot_path) and os.path.getsize(shot_path) > 0:
            saved_shot = str(shot_path)

    st = app.status()
    return {
        "bundle": bundle["dir"],
        "panels": target_panels,
        "seeded": seeded,
        "states": states,
        "errors": st["errors"],
        "error_files": st["error_files"],
        "shot": saved_shot,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Replay a Vaultr feedback bundle inside an isolated Herdr sandbox.")
    ap.add_argument("--bundle", help="Path to feedback bundle directory (containing ui-tree.json / feedback.md)")
    ap.add_argument("--panel", action="append", dest="panels", help="Panel mod id to open and inspect (repeatable)")
    ap.add_argument("--seed-quotas", help="Optional JSON file with raw/sanitized quotas payload to seed into ob-quotas")
    ap.add_argument("--out", help="Optional PNG output path for rendered window screenshot")
    args = ap.parse_args(argv)

    quotas_override = None
    if args.seed_quotas:
        with open(args.seed_quotas, encoding="utf-8") as f:
            quotas_override = json.load(f)

    application = App()
    application.start()
    try:
        result = replay_bundle(
            application,
            args.bundle,
            panels=args.panels,
            quotas_override=quotas_override,
            shot_path=args.out,
        )
        print(json.dumps(result, indent=2))
        if result["errors"] or result["error_files"]:
            return 1
        return 0
    finally:
        application.stop()


if __name__ == "__main__":
    sys.exit(main())
