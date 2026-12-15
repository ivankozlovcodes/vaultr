// Notes mode of the quick switcher (a query starting with "[["): the vault's notes, to put a link to one into the
// terminal the switcher opened over, the way "[[" completes a link in Obsidian. Nothing here imports Herdr or gpui:
// main.js passes the host calls in, so test/test_ob_switcher.py runs this file under node.
import { expandPath, hiddenOrDanger } from "./touches.js";

export const MAX_NOTE_ROWS = 50;
const LINKABLE = /\.(md|canvas)$/i;
const noMd = (rel) => rel.replace(/\.md$/i, "");

export const noteTitle = (rel) => noMd(rel.split("/").pop());
export const noteFolder = (rel) => (rel.includes("/") ? rel.slice(0, rel.lastIndexOf("/")) : "");
// The link for a vault-relative path: the full path without .md, which Obsidian resolves and rewrites on a move.
export const linkFor = (rel) => `[[${noMd(rel)}]]`;

// The files a link can point to: notes and canvases outside hidden and danger folders (the vault's rule, touches.js).
export function linkable(files) {
  return files.filter((rel) => LINKABLE.test(rel) && !hiddenOrDanger(rel));
}

// The vault in obsidian.json (the same file the obsidian mod reads) and its linkable files, newest first when rg is
// there. host: { exec, readTextFile, appHome, home }. Returns { root, files, error }.
export async function loadNotes({ exec, readTextFile, appHome, home }) {
  let set = null;
  try { set = JSON.parse((await readTextFile(`${appHome}/obsidian.json`)) ?? "{}")?.vault; } catch { /* missing or broken: no vault */ }
  const root = typeof set === "string" ? expandPath(set, home) : null;
  if (!root) return { root: null, files: [], error: "No vault set: choose one in Settings, Vault." };
  let out;
  try {
    const r = await exec("rg", ["--files", "--sortr", "modified", "-g", "*.md", "-g", "*.canvas"], { cwd: root });
    if (r.code > 1) throw new Error(r.stderr);
    out = r.stdout;
  } catch {
    try {
      const r = await exec("find", [".", "-type", "f", "-not", "-path", "*/.*"], { cwd: root });
      if (r.code !== 0) throw new Error(r.stderr);
      out = r.stdout.replace(/^\.\//gm, "");
    } catch (e) {
      return { root, files: [], error: `Can't list the vault: ${String(e?.message ?? e).trim() || root}` };
    }
  }
  const files = String(out ?? "").split("\n").filter(Boolean).map((rel) => rel.replace(/\\/g, "/"));
  return { root, files: linkable(files), error: null };
}

// The ranked list: [{ item, hits, score }], at most `max`. No query: the listing's order (newest first). With one,
// a match on the title beats a match on the path (minus 4, the switcher's rule for context matches); ties keep the
// listing's order. match is the switcher's fuzzy(query, text) -> { score, hits } or null.
export function noteRows({ files = [], query = "", match, max = MAX_NOTE_ROWS } = {}) {
  const text = String(query ?? "").trim();
  const item = (rel) => ({ key: `note:${rel}`, kind: "note", label: noteTitle(rel), context: noteFolder(rel), rel, link: linkFor(rel) });
  if (!text) return files.slice(0, max).map((rel) => ({ item: item(rel), hits: [] }));
  const scored = [];
  files.forEach((rel, i) => {
    const title = match(text, noteTitle(rel));
    const path = title ? null : match(text, noMd(rel));
    if (!title && !path) return;
    scored.push({ item: item(rel), hits: title ? title.hits : [], score: title ? title.score : path.score - 4, i });
  });
  scored.sort((a, b) => Math.round(b.score) - Math.round(a.score) || a.i - b.i);
  return scored.slice(0, max).map(({ i, ...row }) => row);
}

// Puts text into a terminal's prompt as one paste, without pressing Enter (the obsidian mod's rule, agent.js): the
// clipboard holds the text for a moment, the terminal's pane takes the keyboard, and terminal.paste pastes it the
// way Cmd+V does. The clipboard's text is put back afterwards. cx must outlive the await: call it in a spawned task.
export async function pasteInto(terminal, text, { cx, run }) {
  const before = cx.read_from_clipboard();
  cx.write_to_clipboard(text);
  run("pane.focus", { terminal });
  run("terminal.paste");
  await cx.sleep(400);
  if (before !== undefined && cx.read_from_clipboard() === text) cx.write_to_clipboard(before);
}
