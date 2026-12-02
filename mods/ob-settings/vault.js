// The Vault tab: the vault folder the obsidian mod reads from ${appHome()}/obsidian.json. Only that key is
// written here. Unset means no vault: the Notes panel and daily notes are off until one is set. Other keys in
// the file are kept (the obsidian mod still honours its daily-note and editor keys if they are there by hand).
// Removing the last key deletes the file. The rules (what a value is, what a merge does, when a folder is
// refused) are in ./vault_rules.js. The obsidian mod re-reads the file within a few seconds, so nothing needs
// restarting. What this tab shares with the Feedback tab is in ./folder_tab.js.
//
// A save shows the saved value at once, and the banner says what happened.
import { InputState } from "gpui-base";
import * as fs from "fs/promises";
import { appHome, exec, home, readTextFile, writeTextFile, window as appWindow } from "herdr";
import { tilde } from "./kit.js";
import { expandPath, parseVault, mergeOwn, vaultProblem } from "./vault_rules.js";
import { shown, isSet, readObject, queue, refused, droppedPath, body, folderRow } from "./folder_tab.js";

const FILE = () => `${appHome()}/obsidian.json`;
const KEY = "vault";
const FIELD = { label: "Vault folder", placeholder: "e.g. ~/Notes",
  about: "The folder of your vault. The Notes panel and daily notes use this folder and no other." };
const SOON = " The Notes panel switches within a few seconds.";
const INTRO = "Set your vault folder once. Daily notes follow Obsidian's own daily-notes settings in that vault. " +
  "The editor is $VISUAL, then $EDITOR, then vi.";

const platformOf = () => appWindow()?.platform ?? "macos";

// Whether a folder exists. Asks the system: the app has no stat call.
async function isDir(path) {
  const r = platformOf() === "windows"
    ? await exec("cmd", ["/c", "if", "exist", `"${path}\\"`, "(exit 0)", "else", "(exit 1)"]).catch(() => ({ code: 1 }))
    : await exec("test", ["-d", path]).catch(() => ({ code: 1 }));
  return r.code === 0;
}

// Reads obsidian.json into st.own (what the file holds) and st.root (the vault in use).
// Does not touch the input: the person's typing stays as it is.
async function readOwn(host) {
  const st = host.state.vault;
  const { own, error } = await readObject(FILE());
  st.own = own;
  st.error = error;
  st.root = typeof own[KEY] === "string" ? expandPath(own[KEY], home()) : null;
}

// Writes the vault key (null removes it). Re-reads the file first and writes against that text.
async function write(host, value) {
  const st = host.state.vault;
  const file = FILE();
  if (st.error) { st.notice = { level: "error", text: st.error }; return; }
  if (value !== null) {
    const abs = expandPath(value, home());
    const problem = vaultProblem(tilde(abs), await isDir(abs));
    if (problem) { st.notice = { level: "error", text: problem }; return; }
  }
  try {
    const text = await readTextFile(file);
    const own = text == null ? {} : JSON.parse(text);
    const next = mergeOwn(own, KEY, value);
    if (Object.keys(next).length === 0 && Object.keys(own).length > 0) await fs.unlink(file);
    else await writeTextFile(file, JSON.stringify(next, null, 2) + "\n", text);
    // Shown at once: the file's content and the input.
    st.own = next;
    st.input.set_value(shown(value ?? ""));
    st.notice = { level: "ok", text: value === null
      ? `Cleared the vault folder: the Notes panel and daily notes are off until you set it.${SOON}`
      : `Saved the vault folder.${SOON}` };
  } catch (e) {
    st.notice = { level: "error", text: `Could not save the vault folder to ${tilde(file)}: ${e?.message ?? e}` };
  }
  await readOwn(host);
}

// The typed folder, checked. A refused one is shown as an error and nothing is written.
function save(host, cx) {
  const st = host.state.vault;
  const parsed = parseVault(st.input.value(), home());
  if (refused(st, cx, parsed)) return;
  queue(st, cx, () => write(host, parsed.value));
}

// A folder dropped from Finder populates the input and saves through the same checks.
function dropFolder(host, paths, cx) {
  const val = droppedPath(paths, expandPath);
  if (val === null) return;
  host.state.vault.input.set_value(val);
  save(host, cx);
}

export function init(host, cx) {
  const st = { own: {}, root: null, error: null, notice: null, chain: Promise.resolve() };
  st.input = InputState.new({ placeholder: FIELD.placeholder, value: "" });
  st.input.on("submit", (_e, cx) => save(host, cx));
  host.state.vault = st;
  // The input is filled from the file only at open: after that the field is changed by its own Save.
  cx.spawn(async (cx) => { await readOwn(host); st.input.set_value(shown(st.own[KEY])); cx.notify(); });
}

export function render(host, t) {
  const st = host.state.vault;
  const set = isSet(st.own[KEY]);
  const status = !set ? "Not set: the Notes panel and daily notes are off until you set it."
    : st.root ? "Set in obsidian.json. Clear it to disable Notes and daily notes."
    : "Set in obsidian.json, but not a full path (~/... or /...): the Notes panel and daily notes are off until you fix it.";
  const row = folderRow(t, {
    id: `vt-${KEY}`, field: FIELD, input: st.input, status,
    onDrop: (paths, cx) => dropFolder(host, paths, cx),
    buttons: [
      { id: `vt-save-${KEY}`, text: "Save", primary: true, onClick: (cx) => save(host, cx) },
      { id: `vt-clear-${KEY}`, text: "Clear", onClick: set ? (cx) => queue(st, cx, () => write(host, null)) : null },
    ],
  });
  return body(t, st, { intro: INTRO, file: FILE(), row });
}
