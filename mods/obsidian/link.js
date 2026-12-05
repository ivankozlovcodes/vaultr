// Terminal link handler for vault .md and .canvas files (local, remote, file:// URIs, and vault-relative paths).
import { home, readTextFile, window } from "herdr";
import { vaultAbsPath } from "./config.js";
import { linkCandidates, linkLine } from "./links.js";
import { config, open } from "./vault.js";

export async function handleLink(click) {
  if (click?.link?.kind !== "file") return "pass";
  let cfg;
  try {
    cfg = await config();
  } catch {
    return "pass";
  }
  const caseInsensitive = (window()?.platform ?? "macos") === "macos";
  const candidates = linkCandidates(click, cfg, { home: home(), caseInsensitive });
  for (const rel of candidates) {
    const abs = vaultAbsPath(cfg.root, rel);
    if (!abs) continue;
    const text = await readTextFile(abs).catch(() => null);
    if (text !== null) {
      const how = cfg.linkTarget === "viewer" && !rel.toLowerCase().endsWith(".md") ? "obsidian" : cfg.linkTarget;
      try {
        await open(rel, how, linkLine(click));
        return "handled";
      } catch {
        return "pass";
      }
    }
  }
  return "pass";
}
