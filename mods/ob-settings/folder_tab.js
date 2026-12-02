// folder_tab.js: what the Vault and Feedback tabs share. Each tab is one folder field kept under one key of a JSON
// file in the Herdr app folder: the same file reading, the same turn-taking for writes, the same banner and row.
// What differs stays in the tab: its file and key, its texts, what a folder must be, and how the file is written.
import { div } from "gpui-kit";
import { h_flex, v_flex, Input } from "gpui-base";
import { home, readTextFile } from "herdr";
import { S, alpha, tilde } from "./kit.js";

export const shown = (v) => (typeof v === "string" ? v : "");
export const isSet = (v) => shown(v).trim() !== "";
export const shortPath = (p) => {
  const h = home();
  return h ? tilde(p) : p;
};

// A settings file that holds one JSON object -> { own, error }. A missing file is {}. One that cannot be used gives
// {} and the error to show; the tab writes nothing until it is fixed.
export async function readObject(file) {
  try {
    const text = await readTextFile(file);
    if (text == null) return { own: {}, error: null };
    const own = JSON.parse(text);
    if (!own || typeof own !== "object" || Array.isArray(own)) throw new Error("not a JSON object");
    return { own, error: null };
  } catch (e) {
    return { own: {}, error: `${tilde(file)} can't be read (${e?.message ?? e}). Fix it by hand; nothing is written until then.` };
  }
}

// Runs `write` after any earlier one of this tab (st.chain). An error it throws becomes the notice.
export async function inTurn(st, write) {
  const job = st.chain.then(write);
  st.chain = job.catch(() => {});
  try { await job; } catch (e) { st.notice = { level: "error", text: String(e?.message ?? e) }; }
}

// The same, then redraws the dialog.
export function queue(st, cx, write) {
  const done = inTurn(st, write);
  cx.spawn(async (cx) => {
    await done;
    cx.notify();
  });
}

// True when a typed folder was refused: the reason is shown and nothing is written.
export function refused(st, cx, parsed) {
  if (!parsed.error) return false;
  st.notice = { level: "error", text: parsed.error };
  cx.notify();
  return true;
}

// The first path of a drop from Finder, as the field shows it (~ for the home folder); null for a drop without one.
export function droppedPath(paths, expand) {
  const raw = Array.isArray(paths) ? paths.find((p) => typeof p === "string" && p.trim()) : null;
  if (!raw) return null;
  return shortPath(expand(raw, home()) ?? raw.trim());
}

export function banner(t, text, level) {
  const c = level === "ok" ? t.ansi2 : t.blocked;
  return h_flex().mb(10).px(10).py(7).rounded(S.radiusLg).bg(alpha(c, 0.12)).border_1().border_color(alpha(c, 0.5))
    .text_size(S.textSm).text_color(t.foreground)
    .child(div().min_w(0).child(text));
}

// The tab: intro, the file error and the last notice, the folder row, and the note about other keys.
export function body(t, st, { intro, file, row }) {
  const kids = [div().pb(10).text_size(S.textSm).text_color(t.dim).child(intro)];
  if (st.error) kids.push(banner(t, st.error, "error"));
  if (st.notice) kids.push(banner(t, st.notice.text, st.notice.level));
  kids.push(row);
  kids.push(div().pt(12).text_size(S.textXs).text_color(t.dim).child(`Other keys in ${tilde(file)} are kept as they are.`));
  return v_flex().w_full().justify_start().children(kids);
}

// The folder row: label, what it is for, the input with its buttons, and the status line.
// buttons: [{ id, text, primary, onClick }]; a button without onClick is drawn disabled.
export function folderRow(t, { id, field, input, status, onDrop, buttons }) {
  const btn = ({ id, text, primary = false, onClick = null }) => {
    const el = h_flex().id(id).h(26).px(10).rounded(S.radius).items_center().text_size(S.textSm).font_medium();
    if (!onClick) return el.border_1().border_color(t.border).text_color(t.dim).child(text);
    el.cursor_pointer().on_click((_e, cx) => onClick(cx));
    return primary
      ? el.bg(t.accent).text_color(t.accent_foreground).hover((s) => s.opacity(0.88)).child(text)
      : el.border_1().border_color(t.input).text_color(t.foreground).hover((s) => s.bg(t.hover)).child(text);
  };
  let controls = h_flex().w_full().gap(8).items_center()
    .child(h_flex().flex_1().min_w(0).h(28).px(8).rounded(S.radiusLg).bg(t.background).border_1().border_color(t.input).items_center()
      .child(div().flex_1().min_w(0).child(Input.new(input).h_full().text_size(S.text).text_color(t.foreground))));
  for (const b of buttons) controls = controls.child(btn(b));
  return v_flex().id(id).w_full().gap(6).py(14).border_b(1).border_color(t.border)
    .on_drop((e, cx) => onDrop(e?.paths, cx))
    .child(div().text_size(S.text + 1).text_color(t.foreground).child(field.label))
    .child(div().text_size(S.textSm).text_color(t.dim).child(field.about))
    .child(controls)
    .child(div().text_size(S.textXs).text_color(t.dim).child(status));
}
