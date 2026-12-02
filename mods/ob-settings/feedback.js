// The Feedback tab: configures the folder where feedback bundles are saved
// (`${appHome()}/feedback.json`, key "folder"). Unset means the feedback dialog
// asks the user to choose a folder before writing a bundle. Other keys in
// feedback.json are preserved, and clearing the last key removes the file.
// What this tab shares with the Vault tab is in ./folder_tab.js.
import { InputState } from "gpui-base";
import * as fs from "fs/promises";
import { appHome, checking, exec, home, pickFolder, readTextFile, window as appWindow, writeTextFile } from "herdr";
import { tilde } from "./kit.js";
import { expandFeedbackPath, parseFeedbackFolder, mergeFeedbackOwn } from "./feedback_rules.js";
import { ensureDir } from "./feedback_bundle.js";
import { shown, isSet, shortPath, readObject, inTurn, queue, refused, droppedPath, body, folderRow } from "./folder_tab.js";

const FILE = () => `${appHome()}/feedback.json`;
const KEY = "folder";
const FIELD = {
  label: "Feedback folder",
  placeholder: "e.g. ~/Feedback/vaultr",
  about: "Each feedback submission creates a timestamped subfolder here with feedback.md, screenshot.png, ui-tree.json, and diagnostics.log.",
};
const INTRO = "Choose where Vaultr saves feedback bundles. Each submission writes a self-contained folder you can inspect or share.";

const platformOf = () => appWindow()?.platform ?? "linux";

// Reads feedback.json into st.own and st.root without overwriting what the user is typing.
async function readOwn(host) {
  const st = host.state.feedback;
  const { own, error } = await readObject(FILE());
  st.own = own;
  st.error = error;
  st.root = typeof own[KEY] === "string" ? expandFeedbackPath(own[KEY], home()) : null;
}

// Writes the folder key (null removes it). Creates the target directory first when setting a folder.
async function write(host, value) {
  const st = host.state.feedback;
  const file = FILE();
  if (st.error) {
    st.notice = { level: "error", text: st.error };
    return;
  }
  let abs = null;
  if (value !== null) {
    abs = expandFeedbackPath(value, home());
    if (!abs) {
      st.notice = { level: "error", text: "The feedback folder must be a full path: ~/... or /..." };
      return;
    }
    try {
      await ensureDir(abs, exec, platformOf());
    } catch (e) {
      st.notice = { level: "error", text: `Could not create ${shortPath(abs)}: ${e?.message ?? e}` };
      return;
    }
  }
  try {
    const text = await readTextFile(file);
    let own = {};
    if (text != null) {
      own = JSON.parse(text);
      if (!own || typeof own !== "object" || Array.isArray(own)) throw new Error("not a JSON object");
    }
    const next = mergeFeedbackOwn(own, value);
    if (Object.keys(next).length === 0) {
      if (text != null) {
        try { await fs.unlink(file); } catch {}
      }
    } else {
      await writeTextFile(file, JSON.stringify(next, null, 2) + "\n", text);
    }
    st.own = next;
    st.input.set_value(shown(value ?? ""));
    st.notice = {
      level: "ok",
      text: value === null
        ? "Cleared the feedback folder."
        : `Saved feedback folder: ${shortPath(abs)}.`,
    };
  } catch (e) {
    st.notice = { level: "error", text: `Could not save the feedback folder to ${tilde(file)}: ${e?.message ?? e}` };
  }
  await readOwn(host);
}

// The typed folder, checked. A refused one is shown as an error and nothing is written.
function save(host, cx) {
  const st = host.state.feedback;
  const parsed = parseFeedbackFolder(st.input.value(), home());
  if (refused(st, cx, parsed)) return;
  queue(st, cx, () => write(host, parsed.value));
}

// A folder dropped from Finder populates the input and saves through the same checks.
function dropFolder(host, paths, cx) {
  const val = droppedPath(paths, expandFeedbackPath);
  if (val === null) return;
  host.state.feedback.input.set_value(val);
  save(host, cx);
}

function browse(host, cx) {
  const st = host.state.feedback;
  cx.spawn(async (cx) => {
    const picked = await pickFolder({ prompt: "Choose" });
    if (!picked) return;
    const val = shortPath(picked);
    st.input.set_value(val);
    const parsed = parseFeedbackFolder(val, home());
    if (refused(st, cx, parsed)) return;
    await inTurn(st, () => write(host, parsed.value));
    cx.notify();
  });
}

export function init(host, cx) {
  const st = { own: {}, root: null, error: null, notice: null, chain: Promise.resolve() };
  st.input = InputState.new({ placeholder: FIELD.placeholder, value: "" });
  st.input.on("submit", (_e, cx) => save(host, cx));
  host.state.feedback = st;
  if (!checking()) {
    cx.spawn(async (cx) => {
      await readOwn(host);
      st.input.set_value(shown(st.own[KEY]));
      cx.notify();
    });
  }
}

export function focus(host) {
  host.state.feedback?.input?.focus?.();
}

export function command(host, verb, _arg, cx) {
  if (verb === "feedback-browse") { browse(host, cx); return true; }
  if (verb === "feedback-clear") { queue(host.state.feedback, cx, () => write(host, null)); return true; }
  return false;
}

export function render(host, t) {
  const st = host.state.feedback;
  const set = isSet(st.own[KEY]);
  const status = !set
    ? "Not set: choose a folder here (or when submitting feedback) to save feedback bundles."
    : st.root
      ? `Saving feedback bundles to ${shortPath(st.root)}.`
      : "Set in feedback.json, but not a full path (~/... or /...): fix it before saving feedback.";
  const row = folderRow(t, {
    id: "fb-folder", field: FIELD, input: st.input, status,
    onDrop: (paths, cx) => dropFolder(host, paths, cx),
    buttons: [
      { id: "fb-browse", text: "Browse…", onClick: (cx) => browse(host, cx) },
      { id: "fb-save", text: "Save", primary: true, onClick: (cx) => save(host, cx) },
      { id: "fb-clear", text: "Clear", onClick: set ? (cx) => queue(st, cx, () => write(host, null)) : null },
    ],
  });
  return body(t, st, { intro: INTRO, file: FILE(), row });
}
