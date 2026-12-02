// vault_rules.js: the decisions behind the Vault tab, as pure functions (no Herdr imports) so
// test/test_ob_settings.py can run them through node. vault.js does the file reads and writes.
//
// The tab sets one key, the vault folder. Null means "remove this key" (an empty field clears it).
// Everything returns new objects. expandPath is the kit's (touches.js): the same rule as mods/obsidian/config.js.
import { expandPath } from "./touches.js";
export { expandPath };

// The value to store for a typed vault folder: { value } (null removes the key) or { error } (not saved).
// The folder must be a full path; the obsidian mod refuses a relative one.
export function parseVault(s, home = "/") {
  const t = String(s ?? "").trim();
  if (!t) return { value: null };
  return expandPath(t, home) ? { value: t } : { error: "The vault folder must be a full path: ~/... or /..." };
}

// obsidian.json with one key set (or removed when value is null). Other keys are kept.
export function mergeOwn(own, key, value) {
  const next = { ...own };
  if (value === null || value === undefined) delete next[key];
  else next[key] = value;
  return next;
}

// Whether the folder a vault path names exists. `isDir` is what the check found. Null when fine.
export function vaultProblem(path, isDir) {
  return isDir ? null : `No folder at ${path}. Create it first, or give another folder; nothing was saved.`;
}
