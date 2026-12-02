// The session titles a tab holds, for the quick switcher's search: the session names the provider facade knows for
// the agents in its panes, manual names, and terminal titles. An agent's terminal title is written by whatever runs
// in the terminal, so it counts only when the agent has no session record and the title reads like one (kit/names.js
// liveTitle); another program's terminal title (a shell's folder) always counts. A shell pane's folder counts too,
// as panels show it: a shell that sets no terminal title is still found by where it is.
// Pure functions (no Herdr or gpui imports, so test/ runs them under node).

import { cleanTitle, liveTitle, shortFolder } from "./names.js";

// tabOf: Map terminal address -> tab id (the panes that show a terminal). agents: agents(). terminals: terminals().
// sessions: provider.sessions() rows [{ address, title, session, transcript }]. panes: panes() (optional, for manual
// pane names and shell folders). home: the home folder, shown as "~".
// -> Map tab id -> [title, ...] (trimmed, no repeats).
export function sessionTitles(tabOf, { agents = [], terminals = [], sessions = [], panes = [], home = "" } = {}) {
  const out = new Map();
  const noteTab = (tab, title) => {
    const text = cleanTitle(title);
    if (tab == null || !text) return;
    const list = out.get(tab) ?? [];
    if (!list.includes(text)) list.push(text);
    out.set(tab, list);
  };
  const note = (address, title) => noteTab(tabOf.get(address), title);
  for (const p of panes ?? []) {
    noteTab(p?.tab, p?.name);
    if (p?.program?.shell && !p.program.agent) noteTab(p.tab, shortFolder(p.cwd, home));
  }
  const recorded = new Set((sessions ?? []).filter((s) => s?.session || s?.transcript).map((s) => s.address));
  for (const a of agents ?? []) note(a?.address, liveTitle(a, recorded.has(a?.address)));
  for (const t of terminals ?? []) {
    note(t?.address, t?.program?.agent ? liveTitle(t, recorded.has(t?.address)) : t?.title);
    note(t?.address, t?.name);
  }
  for (const s of sessions ?? []) note(s?.address, s?.title ?? s?.name);
  return out;
}

// The best-matching title for `query`, by `match(query, text) -> { score, hits } | null` (the switcher's fuzzy).
// -> { title, score, hits } or null.
export function bestTitle(query, titles, match) {
  let best = null;
  for (const title of titles ?? []) {
    const m = match(query, title);
    if (m && (!best || m.score > best.score)) best = { title, score: m.score, hits: m.hits };
  }
  return best;
}
