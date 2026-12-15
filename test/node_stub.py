"""Pieces shared by the tests that run a mod's JS under node with stand-in modules.

A test that writes its own stand-in for a mod's `kit.js` appends KIT_HELPERS_JS: the kit helpers every panel uses for
its own view state and its command loop, with the kit's own behaviour (kit/kit.js: lsGet, lsSet, splitCmd).
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

KIT_HELPERS_JS = (
    "export function lsGet(k, fallback = null) {\n"
    "  try { const raw = localStorage.getItem(k); return raw == null ? fallback : JSON.parse(raw) ?? fallback; } catch { return fallback; }\n"
    "}\n"
    "export function lsSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* storage off */ } }\n"
    "export function splitCmd(c) {\n"
    "  const s = String(c ?? \"\");\n"
    "  const i = s.indexOf(\":\");\n"
    "  return i < 0 ? [s, \"\"] : [s.slice(0, i), s.slice(i + 1)];\n"
    "}\n"
    "export function mark(el) { return el; }\n"
    "export function locateCommand() { return false; }\n"
    "export async function readReplayJson() { return null; }\n"
    "export function renderFrame() { return null; }\n"
    "export function withRenderSnapshot(fn) { return fn(null); }\n"
)

NODE = shutil.which("node")


def run_module(code, payload=None, env=None, timeout=60):
    """Run `code` as an ES module under node, with `payload` as JSON on stdin. -> what it printed, parsed as JSON."""
    if not NODE:
        raise unittest.SkipTest("node is not installed")
    res = subprocess.run([NODE, "--input-type=module", "-e", code], input=json.dumps(payload),
                         capture_output=True, text=True, timeout=timeout, env=env)
    if res.returncode != 0:
        raise AssertionError(f"node failed:\n{res.stderr}")
    return json.loads(res.stdout)


def call_module(module, alias, body, payload=None, consts="", env=None, undefined_as_null=False):
    """Import `module` (a path or a file: URL) as `alias`, run `body` (JS that returns a value) and return that value.
    `P` is `payload` in the body; `consts` is more JS put before it."""
    text = str(module)
    url = text if text.startswith("file:") else Path(text).as_uri()
    out = "out === undefined ? null : out" if undefined_as_null else "out"
    code = (f"import * as {alias} from {json.dumps(url)};\n"
            f"const P = {json.dumps(payload)};\n"
            f"{consts}"
            f"const out = (() => {{ {body} }})();\n"
            f"console.log(JSON.stringify({out}));\n")
    return run_module(code, env=env)


APP_MODULES = ("gpui-kit", "gpui-base", "herdr")


def local_imports(src, *names, fs=None):
    """A mod file's source with its imports of the app's modules (default: gpui-kit, gpui-base, herdr) pointed at
    stand-in files next to it (./gpui-kit.js, ...). `fs` is where `fs/promises` should come from, when given."""
    for name in names or APP_MODULES:
        src = src.replace(f'from "{name}"', f'from "./{name}.js"')
    if fs:
        src = src.replace('from "fs/promises"', f'from "{fs}"')
    return src
