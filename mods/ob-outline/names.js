// One naming rule for panes (copied into each mod by kit/sync.sh; kit.js re-exports it). Pure: no Herdr or gpui
// imports, so test/test_kit_names.py runs it under node.
//
// A pane is named for what it runs: an agent by its session title (else its program's name or folder), a shell by its
// folder, a mod by its panel's name, any other program by its name. A tab keeps its own name; a pane's label never
// repeats the tab's name when another candidate exists (a tab is often named after its first program, so the pane
// would read the same).
//
// paneLabel(pane, ctx): pane = { kind?, program?: { name, agent?, shell? }, title?, cwd?, mod? }, where kind is
//   "agent" | "shell" | "mod" | "program" (worked out from program, ctx.sessionTitle, and mod when absent).
//   ctx = { sessionTitle?, hasSession?, folder?, home?, panelName?, tabName? }: the agent's session title (feed terms
//   name, or the agent's title), whether the agent has a session record (then its terminal title is never used), the
//   folder (else the pane's cwd), the home directory, the mod's panel name, the tab's name.

const LONG_FOLDER = 24;   // characters: a longer folder keeps only its last two parts

// Trims whitespace and drops leading spinners/emoji/stray punctuation while preserving paths (~ /),
// opening brackets/quotes, and leading hashes (#123). Symbol-only titles (other than ~ or /) clean to "".
export function cleanTitle(s) {
  const out = String(s ?? "").trim().replace(/^[^\p{L}\p{N}~/#("'\[{“‘]+/u, "").trim();
  if (!out) return "";
  return /^[~/]/.test(out) || /[\p{L}\p{N}]/u.test(out) ? out : "";
}

// Meaningful terminal title: has a word (two letters in a row; "0: 0" and "12:30" have none), holds no path
// (a part that starts with ~, / or a drive letter), is not user@host, and is not just the program's own name/key.
export function tellingTitle(title, program) {
  const live = cleanTitle(title);
  if (!live) return "";
  const prog = String(program?.name ?? "").trim();
  const key = String(program?.key ?? "").trim().toLowerCase();
  if (!/\p{L}{2}/u.test(live)) return "";
  if (/(^|\s)(~|\/|[A-Za-z]:\\)/.test(live) || live.includes("@")) return "";
  if (prog && live === prog) return "";
  if (key && live.toLowerCase() === key) return "";
  return live;
}

// The terminal title as a name of last resort. Whatever runs in the terminal writes it (often a personal title
// script), so it counts only when the agent has no session record at all (hasSession false) and it is telling.
export function liveTitle(term, hasSession) {
  return hasSession ? "" : tellingTitle(term?.title, term?.program);
}

// The folder as people write it: home as "~", and a long path cut to its last two parts ("…/2 Projects/vaultr").
export function shortFolder(folder, home) {
  let s = String(folder ?? "").trim();
  if (!s) return "";
  if (s.length > 1) s = s.replace(/\/+$/, "");
  const h = String(home ?? "").replace(/\/+$/, "");
  if (h && s === h) s = "~";
  else if (h && s.startsWith(h + "/")) s = "~" + s.slice(h.length);
  const parts = s.split("/");
  if (s.length > LONG_FOLDER && parts.length > 2) return "…/" + parts.slice(-2).join("/");
  return s;
}

// The label a tab row shows under its own name when the tab holds one pane: the pane's label, unless it is empty or
// is the tab's name already.
export function paneSecondary(tabName, label) {
  const l = typeof label === "string" ? label.trim() : "";
  if (!l) return null;
  const t = typeof tabName === "string" ? tabName.trim() : "";
  return l === t ? null : l;
}

function kindOf(pane, ctx) {
  if (pane.kind) return pane.kind;
  if (pane.mod) return "mod";
  if (pane.program?.agent || cleanTitle(ctx?.sessionTitle)) return "agent";
  if (pane.program?.shell) return "shell";
  return "program";
}

export function paneLabel(pane = {}, ctx = {}) {
  const p = pane ?? {};
  const c = ctx ?? {};
  // An explicit manual pane rename (pane.rename) always wins (PaneInfo.name or AgentInfo.pane_name).
  const manual = (typeof p.name === "string" && p.name.trim())
    || (typeof p.pane_name === "string" && p.pane_name.trim())
    || "";
  if (manual) return manual;
  const prog = p.program?.name ?? "";
  const folder = shortFolder(c.folder ?? p.cwd, c.home);
  const live = liveTitle(p, Boolean(c.hasSession));
  let candidates;
  switch (kindOf(p, c)) {
    case "agent": candidates = [cleanTitle(c.sessionTitle), live, prog, folder]; break;
    case "shell": candidates = [folder, cleanTitle(p.title), prog]; break;
    case "mod": candidates = [c.panelName, p.mod, cleanTitle(p.title)]; break;
    default: candidates = [prog, cleanTitle(p.title)];
  }
  const texts = candidates.map((x) => (typeof x === "string" ? x.trim() : "")).filter(Boolean);
  if (!texts.length) return "Terminal";
  const tab = typeof c.tabName === "string" ? c.tabName.trim() : "";
  return texts.find((t) => t !== tab) ?? texts[0];
}

// One naming rule for tabs (and single-agent sessions): respect manual tab rename (unless auto-named after the
// lead program), otherwise derive from the lead pane via paneLabel (manual pane.name -> sessionTitle -> live title
// when there is no session record -> program -> folder).
export function tabDisplayName(tab, lead, ctx = {}) {
  const t = tab ?? {};
  const manual = t.named && typeof t.name === "string" ? t.name.trim() : "";
  const prog = String(lead?.program?.name ?? "").trim();
  if (manual && manual !== prog) return manual;
  if (lead) {
    const hasManualPane = Boolean(
      (typeof lead.name === "string" && lead.name.trim())
      || (typeof lead.pane_name === "string" && lead.pane_name.trim()),
    );
    const pName = paneLabel(lead, ctx);
    if (pName && (hasManualPane || pName !== "Terminal")) return pName;
  }
  return manual || String(t.name ?? "").trim();
}
