"""Pieces shared by the tests that run a mod's JS under node with stand-in modules.

A test that writes its own stand-in for a mod's `kit.js` appends KIT_HELPERS_JS: the kit helpers every panel uses for
its own view state and its command loop, with the kit's own behaviour (kit/kit.js: lsGet, lsSet, splitCmd).
"""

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
)
