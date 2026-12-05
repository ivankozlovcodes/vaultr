// config.js: the vault settings the obsidian mod uses, as pure rules (no Herdr imports) so
// test/test_obsidian.py can run them through node. vault.js reads the files and passes the texts in.
//
// Precedence: appHome()/obsidian.json (own keys) beats the vault's .obsidian/daily-notes.json and app.json,
// which beat the defaults. The vault is the `vault` key in obsidian.json and nothing else: unset means no vault,
// with no fallback to Obsidian's own open or last vault. A vault path must be a full path: "~/..." or absolute.
// A relative one is refused, since it would be resolved against the process's folder, not the person's.

const ABSOLUTE = /^([A-Za-z]:[\\/]|\/|\\\\)/;
const LINK_TARGETS = new Set(["obsidian", "viewer", "editor"]);

// A full path with ~ expanded and trailing slashes dropped; null for a relative path.
export function expandPath(p, home) {
  const s = String(p ?? "").trim();
  if (!s) return null;
  if (s === "~" || s.startsWith("~/")) return (home + s.slice(1)).replace(/\/+$/, "");
  if (ABSOLUTE.test(s)) return s.replace(/(.)[\\/]+$/, "$1");
  return null;
}

const trim = (p) => String(p ?? "").replace(/^\/+|\/+$/g, "");

function normalizeLinkTarget(value) {
  const s = typeof value === "string" ? value.trim().toLowerCase() : "";
  return LINK_TARGETS.has(s) ? s : "obsidian";
}

function normalizeRemoteVaults(value) {
  if (!Array.isArray(value)) return [];
  const out = [];
  for (const item of value) {
    if (typeof item !== "string") continue;
    const norm = item.trim().replace(/\\/g, "/").replace(/\/+$/, "");
    if (!norm || norm === "~" || norm === "/") continue;
    if (!norm.startsWith("~/") && !ABSOLUTE.test(norm)) continue;
    if (!out.includes(norm)) out.push(norm);
  }
  return out;
}

// The settings in effect. `own` is obsidian.json parsed; `daily` and `app` are the vault's .obsidian JSON,
// parsed (or {}). Throws "No vault set." when obsidian.json has no vault: there is no other source for one.
export function buildConfig({ own = {}, daily = {}, app = {}, home }) {
  const ownVault = typeof own.vault === "string" && own.vault.trim() ? own.vault : null;
  if (!ownVault) throw noVault();
  const root = expandPath(ownVault, home);
  if (!root) throw new Error(`The vault in obsidian.json must be a full path (~/... or /...), not "${ownVault}".`);
  return {
    root,
    name: root.split(/[\\/]/).pop(),
    editor: Array.isArray(own.editor) && own.editor.length ? own.editor : null,
    linkTarget: normalizeLinkTarget(own.linkTarget),
    remoteVaults: normalizeRemoteVaults(own.remoteVaults),
    daily: {
      folder: trim(own.dailyFolder ?? daily.folder),
      format: own.dailyFormat ?? daily.format ?? "YYYY-MM-DD",
      template: trim(own.dailyTemplate ?? daily.template),
    },
    newFolder: app.newFileLocation === "folder" ? trim(app.newFileFolderPath) : "",
  };
}

// The error for an unset vault. The Notes panel recognises it (`noVault`) and shows its empty state instead.
export const NO_VAULT = "No vault set.";
export function noVault() {
  const e = new Error(NO_VAULT);
  e.noVault = true;
  return e;
}

// What the Notes panel compares between checks: when this changes, the panel reloads its config and its list.
// The texts are the raw files (null when a file is missing), so an edit of any kind shows up.
export function settingsStamp(ownText, dailyText) {
  return JSON.stringify([ownText ?? null, dailyText ?? null]);
}

// Absolute path for a vault-relative note or folder path; null when root is not absolute or rel is empty.
export function vaultAbsPath(root, rel) {
  const base = typeof root === "string" ? root.trim() : "";
  const sub = typeof rel === "string" ? rel.trim().replace(/^[/\\]+/, "") : "";
  if (!base || !sub || !ABSOLUTE.test(base) || /[\x00-\x1f\x7f]/.test(base) || /[\x00-\x1f\x7f]/.test(sub)) return null;
  const sep = base.includes("\\") && !base.includes("/") ? "\\" : "/";
  const cleanBase = base.replace(/(.)[\\/]+$/, "$1");
  const cleanSub = sep === "\\" ? sub.replace(/\//g, "\\") : sub.replace(/\\/g, "/");
  return cleanBase.endsWith(sep) ? `${cleanBase}${cleanSub}` : `${cleanBase}${sep}${cleanSub}`;
}
