// The quick switcher's modes, as pure functions (no Herdr or gpui imports; test/test_ob_switcher.py runs them under
// node). One mode system: Sessions ("go"), Views ("views") and Commands ("commands"), plus Notes ("notes").
//
// - Tab cycles Sessions -> Views -> Commands -> Sessions (Shift+Tab backwards). Move is its own entry point.
// - Typing ">" as the first character, in any mode, enters Commands; deleting it returns to the mode you came from.
// - Typing "[[" first, in any mode, enters Notes (the vault's notes, to link one); it is outside the Tab cycle, and
//   deleting the brackets or pressing Tab leaves it.
// - The header names the current mode, the footer says where Tab goes next, and the placeholder says what to type.

export const MODES = ["go", "views", "commands"];
export const LABEL = { go: "Sessions", views: "Views", commands: "Commands", move: "Move", notes: "Notes" };
export const PLACEHOLDER = {
  go: "Go to a session tab…",
  views: "Find a view…",
  commands: "Run a command…",
  move: "Find a space or a position…",
  notes: "Link a note…",
};

// The mode after `mode` when Tab (step 1) or Shift+Tab (step -1) is pressed.
export function nextMode(mode, step = 1) {
  const i = MODES.indexOf(mode);
  if (i < 0) return MODES[0];
  return MODES[(((i + step) % MODES.length) + MODES.length) % MODES.length];
}

// True when the query starts with ">" (leading spaces ignored): the query is a command query.
export function isCommandQuery(query) {
  return String(query ?? "").trimStart().startsWith(">");
}

// True when the query starts with "[[" (leading spaces ignored): the query is a note query.
export function isNotesQuery(query) {
  return String(query ?? "").trimStart().startsWith("[[");
}

// The modes a prefix enters and deleting it leaves: Commands (">") and Notes ("[[").
export function isPrefixMode(mode) { return mode === "commands" || mode === "notes"; }

// The query without its ">" or "[[" prefix (and a closing "]]"), trimmed; the text as typed when there is no prefix.
export function bodyOf(query) {
  const s = String(query ?? "");
  if (isCommandQuery(s)) return s.trimStart().slice(1).trim();
  if (isNotesQuery(s)) return s.trimStart().slice(2).replace(/\]{1,2}$/, "").trim();
  return s;
}

// The mode the switcher is in after its query changed. `base` is the mode a prefix came from (Everything or Views),
// never a prefix mode itself. Returns { mode, base }.
export function modeForQuery(mode, base, query) {
  const back = isPrefixMode(base) ? "go" : base ?? "go";
  const want = isCommandQuery(query) ? "commands" : isNotesQuery(query) ? "notes" : null;
  if (want) return { mode: want, base: isPrefixMode(mode) ? back : mode };
  if (isPrefixMode(mode)) return { mode: back, base: back };
  return { mode, base: mode };
}

// The text the input shows in `mode`: Commands gets a ">" prefix, Notes a "[[", the other modes lose it.
export function queryForMode(mode, query) {
  const body = bodyOf(query);
  if (mode === "notes") return `[[${body}`;
  if (mode !== "commands") return body;
  return body ? `> ${body}` : ">";
}

export function headerLabel(mode) { return LABEL[mode] ?? LABEL.go; }
export function placeholder(mode) { return PLACEHOLDER[mode] ?? PLACEHOLDER.go; }
// The footer hint after the tab key: where Tab goes next.
export function tabHint(mode) { return `→ ${LABEL[nextMode(mode)]}`; }

// Whether a row of the ranked list belongs to a mode. Sessions focuses on session tabs & spaces only
// (Views and Commands have their own modes).
export function allowsRow(mode, item) {
  const kind = item?.kind;
  if (mode === "notes") return kind === "note";
  if (mode === "views") return kind === "view";
  if (mode === "commands") return kind !== "view";
  if (mode === "go") return kind === "tab" || kind === "space";
  return true;
}

// Rows that need arguments (disabled) go after every runnable row; the order inside each group is kept.
export function sinkDisabled(rows) {
  return [...rows.filter((r) => !r.item?.disabled), ...rows.filter((r) => r.item?.disabled)];
}
