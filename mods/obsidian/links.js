// links.js: pure rules for mapping Ctrl/Cmd-clicked terminal file links (local, remote,
// file:// URIs, or vault-relative paths) to candidate vault-relative note paths.
// No Herdr imports so test/test_obsidian.py can run them directly under node.

const ABSOLUTE = /^([A-Za-z]:\/|\/|\/\/)/;
const WIN_DRIVE = /^[A-Za-z]:\//;
const CONTROL = /[\x00-\x1f\x7f]/;
const VAULT_DOC = /\.(md|canvas)$/i;
const FRAG_LINE = /^L?(\d+)(?::\d+)?(?:-L?\d+(?::\d+)?)?$/i;

function normalizeSlashes(p) {
  const s = String(p ?? "").trim().replace(/\\/g, "/");
  if (!s) return "";
  if (s.startsWith("//")) return "//" + s.slice(2).replace(/\/+/g, "/");
  return s.replace(/\/+/g, "/");
}

function decodePercent(s) {
  try {
    return decodeURIComponent(s);
  } catch {
    return s.replace(/(?:%[0-9a-fA-F]{2})+/g, (run) => {
      try { return decodeURIComponent(run); } catch { return run; }
    });
  }
}

// Parse a file: URI into { path, line }. Handles empty/localhost/remote authorities,
// Windows /C:/... paths, %20-encoded spaces, and optional #L<n> line fragments.
export function parseFileUri(raw) {
  const s = String(raw ?? "").trim();
  if (!/^file:/i.test(s)) return null;
  let rest = s.slice(5);
  let line = null;
  const hashIdx = rest.indexOf("#");
  if (hashIdx >= 0) {
    const frag = rest.slice(hashIdx + 1);
    const m = FRAG_LINE.exec(frag);
    if (m) line = Number(m[1]) || null;
    rest = rest.slice(0, hashIdx);
  }
  const qIdx = rest.indexOf("?");
  if (qIdx >= 0) rest = rest.slice(0, qIdx);
  if (rest.startsWith("//") || rest.startsWith("\\\\")) {
    const after = rest.slice(2);
    const slash = after.search(/[\\/]/);
    if (slash < 0) return null;
    rest = after.slice(slash);
  }
  let path = decodePercent(rest).replace(/\\/g, "/");
  if (/^\/[A-Za-z]:\//.test(path)) path = path.slice(1);
  path = normalizeSlashes(path);
  return path ? { path, line } : null;
}

// Strip trailing sentence punctuation and :line / :line:column suffixes from plain paths.
export function stripLineSuffix(raw) {
  let s = String(raw ?? "").trim();
  if (s.endsWith(".")) s = s.slice(0, -1);
  const nums = [];
  for (let i = 0; i < 2; i++) {
    const idx = s.lastIndexOf(":");
    if (idx <= 0) break;
    const tail = s.slice(idx + 1);
    if (!/^\d+$/.test(tail)) break;
    nums.unshift(Number(tail));
    s = s.slice(0, idx);
  }
  const line = nums.length && nums[0] > 0 ? nums[0] : null;
  return { path: normalizeSlashes(s), line };
}

// Normalize a relative path inside a vault, resolving `.` and bounded `..` without escaping.
// Returns null if empty, contains control chars, or traverses above vault root (in baseRel or rel).
function resolveRel(baseRel, rel) {
  const parts = [];
  if (baseRel) {
    const cleanBase = normalizeSlashes(baseRel).replace(/^\/+/, "");
    if (CONTROL.test(cleanBase)) return null;
    for (const seg of cleanBase.split("/")) {
      if (!seg || seg === ".") continue;
      if (seg === "..") {
        if (!parts.length) return null;
        parts.pop();
      } else {
        parts.push(seg);
      }
    }
  }
  const clean = normalizeSlashes(rel).replace(/^\/+/, "");
  if (!clean || CONTROL.test(clean)) return null;
  for (const seg of clean.split("/")) {
    if (!seg || seg === ".") continue;
    if (seg === "..") {
      if (!parts.length) return null;
      parts.pop();
    } else {
      parts.push(seg);
    }
  }
  return parts.length ? parts.join("/") : null;
}

function stripExactPrefix(path, prefix, caseInsensitive = false) {
  const pref = normalizeSlashes(prefix).replace(/\/+$/, "");
  if (!pref || pref === "/") return null;
  const p = caseInsensitive ? path.toLowerCase() : path;
  const pre = caseInsensitive ? pref.toLowerCase() : pref;
  if (p === pre) return "";
  if (p.startsWith(`${pre}/`)) return path.slice(pref.length + 1);
  return null;
}

function matchRemotePrefix(path, rv, { localOnly = false, home = null, caseInsensitive = false } = {}) {
  const out = [];
  if (rv.startsWith("~/")) {
    const tail = rv.slice(2);
    if (!tail) return out;
    if (localOnly) {
      const normHome = normalizeSlashes(home).replace(/\/+$/, "");
      if (!normHome) return out;
      const expanded = `${normHome}/${tail}`;
      const hit = stripExactPrefix(path, expanded, caseInsensitive || WIN_DRIVE.test(expanded));
      if (hit !== null) out.push(hit);
      return out;
    }
    if (path.startsWith("~/")) {
      const hit = stripExactPrefix(path, rv, false);
      if (hit !== null) out.push(hit);
      return out;
    }
    if (ABSOLUTE.test(path)) {
      const needle = `/${tail}/`;
      let pos = path.length;
      while ((pos = path.lastIndexOf(needle, pos)) >= 0) {
        out.push(path.slice(pos + needle.length));
        if (pos === 0) break;
        pos -= 1;
      }
      if (!out.length) {
        const lower = path.toLowerCase();
        const lowerNeedle = needle.toLowerCase();
        pos = lower.length;
        while ((pos = lower.lastIndexOf(lowerNeedle, pos)) >= 0) {
          out.push(path.slice(pos + needle.length));
          if (pos === 0) break;
          pos -= 1;
        }
      }
      if (!out.length && (path.endsWith(`/${tail}`) || path.toLowerCase().endsWith(`/${tail.toLowerCase()}`))) {
        out.push("");
      }
    }
    return out;
  }
  const hit = stripExactPrefix(path, rv, caseInsensitive || WIN_DRIVE.test(rv));
  if (hit !== null) out.push(hit);
  return out;
}

function matchVaultName(path, name) {
  const out = [];
  if (!name || (!ABSOLUTE.test(path) && !path.startsWith("~/"))) return out;
  const needle = `/${name}/`;
  let pos = path.length;
  while ((pos = path.lastIndexOf(needle, pos)) >= 0) {
    out.push(path.slice(pos + needle.length));
    if (pos === 0) break;
    pos -= 1;
  }
  if (!out.length) {
    const lower = path.toLowerCase();
    const lowerNeedle = needle.toLowerCase();
    pos = lower.length;
    while ((pos = lower.lastIndexOf(lowerNeedle, pos)) >= 0) {
      out.push(path.slice(pos + needle.length));
      if (pos === 0) break;
      pos -= 1;
    }
  }
  if (!out.length) {
    const end = `/${name}`;
    if (path.endsWith(end) || path.toLowerCase().endsWith(end.toLowerCase())) out.push("");
  }
  return out;
}

function vaultFolderOfCwd(cwd, cfg, sortedRemotes, { caseInsensitive = false } = {}) {
  const norm = normalizeSlashes(cwd).replace(/\/+$/, "");
  if (!norm || CONTROL.test(norm)) return null;
  const rootNorm = normalizeSlashes(cfg.root).replace(/\/+$/, "");
  const localHit = stripExactPrefix(norm, rootNorm, caseInsensitive || WIN_DRIVE.test(rootNorm));
  if (localHit !== null) return localHit;
  for (const rv of sortedRemotes) {
    const hits = matchRemotePrefix(norm, rv, { caseInsensitive });
    if (hits.length) return hits[0];
  }
  const byName = matchVaultName(norm, cfg.name);
  if (byName.length) return byName[0];
  return null;
}

// 1-based line number from Herdr's click payload, a file:// #L<n> fragment, or a :line suffix.
export function linkLine(click) {
  const n = click?.link?.line;
  if (Number.isInteger(n) && n > 0) return n;
  const raw = click?.link?.raw;
  if (typeof raw !== "string") return null;
  if (/^file:/i.test(raw.trim())) return parseFileUri(raw)?.line ?? null;
  return stripLineSuffix(raw).line;
}

// Ordered, deduplicated vault-relative `.md` and `.canvas` candidates for a clicked link.
// Verified local paths outside the configured vault (and remoteVaults) return [] so non-vault
// files fall through to the system's default opener.
export function linkCandidates(click, cfg, { home = null, caseInsensitive = false } = {}) {
  if (click?.link?.kind !== "file") return [];
  const rootNorm = normalizeSlashes(cfg?.root).replace(/\/+$/, "");
  if (!rootNorm) return [];

  const localPath = typeof click.link.path === "string" && click.link.path.trim()
    ? normalizeSlashes(click.link.path)
    : null;
  let path = localPath;
  if (!path) {
    const raw = typeof click.link.raw === "string" ? click.link.raw.trim() : "";
    if (!raw) return [];
    path = /^file:/i.test(raw) ? parseFileUri(raw)?.path ?? "" : stripLineSuffix(raw).path;
  }
  if (!path || CONTROL.test(path) || !VAULT_DOC.test(path)) return [];

  const out = [];
  const add = (rel) => {
    if (rel && VAULT_DOC.test(rel) && !out.includes(rel)) out.push(rel);
  };

  // 1. Exact local vault prefix.
  const localHit = stripExactPrefix(path, rootNorm, caseInsensitive || WIN_DRIVE.test(rootNorm));
  if (localHit !== null) {
    const rel = resolveRel("", localHit);
    return rel ? [rel] : [];
  }

  // 2. Explicit remoteVaults prefixes (longest first). For verified local paths, ~/ entries match
  // only against the expanded local home so unrelated subdirectories cannot be hijacked.
  const sortedRemotes = [...(cfg.remoteVaults ?? [])].sort((a, b) => b.length - a.length);
  for (const rv of sortedRemotes) {
    for (const hit of matchRemotePrefix(path, rv, { localOnly: Boolean(localPath), home, caseInsensitive })) {
      add(resolveRel("", hit));
    }
  }

  // Verified local files outside the vault (and not aliased in remoteVaults) stay with the OS opener.
  if (localPath) return out;

  // 3. Vault folder name match on absolute or ~/ paths from remote machines.
  for (const hit of matchVaultName(path, cfg.name)) {
    add(resolveRel("", hit));
  }

  // 4. Relative paths: resolve against a vault cwd first, then against the vault root.
  if (!ABSOLUTE.test(path) && !path.startsWith("~/")) {
    const cwdRel = click?.source?.cwd ? vaultFolderOfCwd(click.source.cwd, cfg, sortedRemotes, { caseInsensitive }) : null;
    if (cwdRel !== null) add(resolveRel(cwdRel, path));
    add(resolveRel("", path));
  }

  return out;
}
