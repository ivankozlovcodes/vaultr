// feedback_capture.js: captures the live window screenshot, UI tree, and diagnostics
// into ${appHome()}/data/ob-feedback/ before opening the ob-feedback dialog.
import * as fs from "fs/promises";
import {
  agents, appHome, exec, focused, home, keys, layout, layouts, machines, panes,
  readTextFile, settings, shared, spaces, terminals, updates, window as appWindow,
  writeTextFile,
} from "herdr";
import { provider } from "./kit.js";
import { runFeedbackCapture, herdrAppCandidates } from "./feedback_bundle.js";

export async function isFeedbackOverlayOpen(overrides = {}) {
  const execFn = overrides.exec ?? exec;
  const homeDir = typeof overrides.home === "function" ? overrides.home() : home();
  const win = typeof overrides.window === "function" ? overrides.window() : appWindow();
  const platform = win?.platform ?? "linux";
  for (const cmd of herdrAppCandidates(homeDir, platform)) {
    try {
      const res = await execFn(cmd, ["status"], { timeout: 1500 });
      if (res?.code !== 0) continue;
      const status = JSON.parse(String(res.stdout ?? ""));
      return Array.isArray(status?.overlays) && status.overlays.includes("ob-feedback");
    } catch {
      // Try next candidate; fall through to false when status is unavailable.
    }
  }
  return false;
}

export function captureFeedbackState(overrides = {}) {
  return runFeedbackCapture({
    appHome,
    home,
    layout,
    layouts,
    focused,
    spaces,
    panes,
    agents,
    terminals,
    machines,
    window: appWindow,
    settings,
    updates,
    keys,
    shared,
    provider,
    exec,
    readTextFile,
    writeTextFile,
    fs,
    ...overrides,
  });
}
