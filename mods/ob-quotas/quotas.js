// Pure quota arithmetic, formatting, stale-cache merging, target resolution, and generic active session pool matching.
// Zero Herdr/gpui imports and zero provider names so test/ can run it directly under node.

import { followTarget } from "./follow_target.js";

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const WRAPPERS = new Set(["env", "nice", "ionice", "node", "bun", "npx", "pnpx", "sh", "bash", "zsh"]);

const providerIdOf = (p) => p?.id ?? p?.provider ?? null;
const machineOfAddr = (addr) => {
  const s = String(addr ?? "");
  const i = s.indexOf("/");
  return i >= 0 ? s.slice(0, i) : null;
};

export function modelFromLabels(labels, app = null) {
  if (!labels || typeof labels !== "object") return null;
  const clean = (v) => {
    if (typeof v !== "string") return null;
    const s = v.trim();
    return s && s.toLowerCase() !== "auto" ? s : null;
  };
  const direct = clean(labels.model);
  if (direct) return direct;
  const appKey = String(app ?? "").trim().toLowerCase();
  if (appKey) {
    const byApp = clean(labels[`${appKey}.model`]);
    if (byApp) return byApp;
  }
  for (const k of Object.keys(labels).sort()) {
    if (k.endsWith(".model")) {
      const v = clean(labels[k]);
      if (v) return v;
    }
  }
  return null;
}

export function resolveQuotaTarget({
  focused: f = null,
  spaces: sp = [],
  panes: ps = [],
  terminals: ts = [],
  agents: ag = [],
  lastAgent = null,
  lastAny = null,
  machineMode = "follow",
} = {}) {
  const agentAddrs = new Set((ag ?? []).map((a) => a.address));
  const isAgentAddr = (addr) => Boolean(addr && agentAddrs.has(addr));
  const activeSpace = (sp ?? []).find((s) => s.id === f?.space) ?? (sp ?? []).find((s) => s.active) ?? sp?.[0] ?? null;
  const activeTab = activeSpace?.tabs?.find((x) => x.id === f?.tab)
    ?? activeSpace?.tabs?.find((x) => x.active)
    ?? activeSpace?.tabs?.[0]
    ?? null;
  const tabPanes = activeTab ? (ps ?? []).filter((p) => p.tab === activeTab.id && p.terminal) : [];
  const tabAgent = tabPanes.find((p) => p.focused && isAgentAddr(p.terminal))
    ?? tabPanes.find((p) => isAgentAddr(p.terminal))
    ?? null;
  const focusTerminal = f?.terminal && isAgentAddr(f.terminal) ? f.terminal : tabAgent?.terminal ?? null;
  const focusPane = f?.terminal && isAgentAddr(f.terminal) ? f.pane : tabAgent?.pane ?? null;
  const focusObj = focusTerminal ? { pane: focusPane, terminal: focusTerminal, agent: true } : null;
  const rAgent = followTarget({ pinned: null, focused: focusObj, last: lastAgent, terminals: ts, wantAgent: true });

  const focusedTabPane = tabPanes.find((p) => p.focused) ?? tabPanes[0] ?? null;
  const anyFocusObj = f?.terminal
    ? { pane: f.pane, terminal: f.terminal, agent: false }
    : (focusedTabPane ? { pane: focusedTabPane.pane, terminal: focusedTabPane.terminal, agent: false } : null);
  const rAny = followTarget({ pinned: null, focused: anyFocusObj, last: lastAny, terminals: ts, wantAgent: false });

  // Prefer an agent in the active pane/tab; otherwise follow the active pane/tab's own terminal
  // rather than sticking to a stale lastAgent from another tab or machine.
  const activeTerminal = focusTerminal
    ? (rAgent.terminal ?? rAny.terminal)
    : (anyFocusObj?.terminal ? rAny.terminal : (rAny.terminal ?? rAgent.terminal));
  const autoMachine = activeTerminal
    ? machineOfAddr(activeTerminal)
    : (activeSpace?.machine ?? null);

  let targetMachine = autoMachine;
  if (machineMode === "local") targetMachine = null;
  else if (typeof machineMode === "string" && machineMode.startsWith("remote:")) targetMachine = machineMode.slice(7);

  return {
    targetMachine,
    sessionAddr: activeTerminal ?? null,
    lastAgent: rAgent.last,
    lastAny: rAny.last,
  };
}

export function quotaFetchDue({
  seeded = false,
  busy = false,
  unavailable = false,
  failedAt = 0,
  entryAt = null,
  now = Date.now(),
  ttl = 5 * 60_000,
  retry = 60_000,
} = {}) {
  if (seeded || busy || unavailable) return false;
  if (failedAt) return now - failedAt >= retry;
  if (!entryAt) return true;
  return now - entryAt >= ttl;
}

export function quotaLevel(remainingPct) {
  if (remainingPct == null || !Number.isFinite(Number(remainingPct))) return "ok";
  const r = Number(remainingPct);
  if (r <= 10) return "over";
  if (r <= 25) return "busy";
  return "ok";
}

export function nextProviderRead(prev, fresh) {
  if (fresh?.state === "unknown" && prev?.state === "ok") {
    return { ...prev, failed: fresh.why || fresh.error || "Refresh failed" };
  }
  return fresh;
}

export function mergeMachineQuotas(prevMachine, freshPayload) {
  const incoming = Array.isArray(freshPayload?.items)
    ? freshPayload.items
    : (Array.isArray(freshPayload) ? freshPayload : null);
  if (!incoming) {
    return {
      at: prevMachine?.at ?? null,
      items: prevMachine?.items ?? [],
      error: freshPayload?.error ?? null,
    };
  }
  const prevById = new Map(
    (prevMachine?.items ?? [])
      .filter((p) => providerIdOf(p))
      .map((p) => [providerIdOf(p), p]),
  );
  const validIncoming = incoming.filter(Boolean);
  const items = validIncoming
    .map((p) => nextProviderRead(prevById.get(providerIdOf(p)), p));
  const allUnknown = validIncoming.length > 0 && validIncoming.every((p) => p.state === "unknown");
  return {
    at: allUnknown ? (prevMachine?.at ?? null) : (freshPayload?.at ?? prevMachine?.at ?? Date.now()),
    items,
    error: freshPayload?.error ?? null,
  };
}

export function formatSpan(ms) {
  if (!Number.isFinite(ms) || ms <= 0) return "0m";
  const totalMin = Math.round(ms / 60000);
  if (totalMin < 1) return "<1m";
  if (totalMin < 60) return `${totalMin}m`;
  const totalHours = Math.floor(totalMin / 60);
  const remMin = totalMin % 60;
  if (totalHours < 24) return remMin ? `${totalHours}h ${remMin}m` : `${totalHours}h`;
  const days = Math.floor(totalHours / 24);
  const remHours = totalHours % 24;
  return remHours ? `${days}d ${remHours}h` : `${days}d`;
}

export function formatWhen(ms) {
  if (!Number.isFinite(ms)) return "";
  const d = new Date(ms);
  const day = DAYS[d.getDay()];
  const h24 = d.getHours();
  const min = d.getMinutes();
  const ampm = h24 >= 12 ? "pm" : "am";
  const h12 = h24 % 12 || 12;
  return min ? `${day} ${h12}:${String(min).padStart(2, "0")}${ampm}` : `${day} ${h12}${ampm}`;
}

export function formatWindow(w, now = Date.now()) {
  const usedRaw = w?.usedPct ?? w?.used;
  const remRaw = w?.remainingPct ?? w?.remaining ?? (usedRaw != null ? 100 - Number(usedRaw) : 100);
  const rawLeft = Number(remRaw);
  const pctLeft = Number.isFinite(rawLeft) ? Math.max(0, Math.min(100, Math.round(rawLeft))) : 100;
  const pctUsed = 100 - pctLeft;
  const level = quotaLevel(remRaw ?? pctLeft);
  const resetAt = w?.resetAt ?? w?.resets_at ?? null;
  if (resetAt && resetAt <= now) {
    return { pctLeft, pctUsed, level, expired: true, subLabel: "Refilled · refresh to update" };
  }
  if (resetAt) {
    return {
      pctLeft,
      pctUsed,
      level,
      expired: false,
      subLabel: `Refills in ${formatSpan(resetAt - now)} · ${formatWhen(resetAt)} · ${pctUsed}% used`,
    };
  }
  if (w?.resets) {
    return { pctLeft, pctUsed, level, expired: false, subLabel: `Resets ${w.resets} · ${pctUsed}% used` };
  }
  return { pctLeft, pctUsed, level, expired: false, subLabel: `${pctUsed}% used` };
}

function argvCommand(argv) {
  const list = Array.isArray(argv) ? argv : typeof argv === "string" ? argv.trim().split(/\s+/) : [];
  let wrapped = false;
  for (let i = 0; i < Math.min(list.length, 6); i++) {
    const tok = String(list[i] ?? "").trim();
    if (!tok) continue;
    if (tok.startsWith("-")) {
      if (wrapped && i + 1 < list.length && /^\d+$/.test(String(list[i + 1] ?? "").trim())) i++;
      continue;
    }
    const lower = tok.toLowerCase();
    const base = lower.split("/").pop();
    if (WRAPPERS.has(base)) {
      wrapped = true;
      continue;
    }
    return { lower, base };
  }
  return null;
}

function detectProvider(providers, session) {
  if (!session || typeof session !== "object") return null;
  if (typeof session.provider === "string" && session.provider.trim()) {
    return session.provider.trim();
  }
  const app = String(session.app ?? "").trim().toLowerCase();
  if (app) {
    for (const p of providers) {
      const pid = providerIdOf(p);
      if (!pid) continue;
      const apps = new Set(
        [pid, p.name, ...(Array.isArray(p.match?.apps) ? p.match.apps : [])]
          .filter(Boolean)
          .map((x) => String(x).trim().toLowerCase()),
      );
      if (apps.has(app)) return pid;
    }
  }
  const cmd = argvCommand(session.argv);
  if (cmd) {
    for (const p of providers) {
      const pid = providerIdOf(p);
      if (!pid) continue;
      const bins = (Array.isArray(p.match?.bins) ? p.match.bins : [pid]).map((x) => String(x).toLowerCase());
      const pkgs = (Array.isArray(p.match?.pkgTokens) ? p.match.pkgTokens : []).map((x) => String(x).toLowerCase());
      if (bins.includes(cmd.base) || pkgs.some((tok) => cmd.lower.includes(tok))) return pid;
    }
  }
  const model = String(session.model ?? "").trim().toLowerCase();
  if (model) {
    for (const p of providers) {
      const pid = providerIdOf(p);
      if (!pid) continue;
      const models = (Array.isArray(p.match?.models) ? p.match.models : []).map((x) => String(x).toLowerCase());
      if (models.some((tag) => model.includes(tag))) return pid;
    }
  }
  return null;
}

function windowModelTags(w) {
  if (Array.isArray(w?.models) && w.models.length) {
    return w.models.map((m) => String(m).trim().toLowerCase()).filter(Boolean);
  }
  return [];
}

function normModelToken(s) {
  return String(s ?? "")
    .replace(/\([^)]*\)/g, " ")
    .trim()
    .toLowerCase()
    .replace(/[\s_]+/g, "-")
    .replace(/-+/g, "-")
    .replace(/^-|-$/g, "");
}

function matchWindowsByModel(windows, rawModel) {
  const sessionModel = normModelToken(rawModel);
  if (!sessionModel) return [];
  if (sessionModel === "auto") {
    return windows.filter((w) => windowModelTags(w).map(normModelToken).includes("auto"));
  }
  let bestTagLen = 0;
  const directScored = windows
    .map((w) => {
      const tags = windowModelTags(w).map(normModelToken).filter((t) => t && t !== "auto");
      let best = 0;
      for (const tag of tags) {
        if (sessionModel.includes(tag) && tag.length > best) best = tag.length;
      }
      if (best > bestTagLen) bestTagLen = best;
      return { w, best };
    })
    .filter((x) => x.best > 0);
  if (bestTagLen > 0) {
    return directScored.filter((x) => x.best === bestTagLen).map((x) => x.w);
  }
  const baseModel = sessionModel.replace(/-(?:max|x?high|medium|low|tiered|default|\d{8})$/, "");
  if (!baseModel.includes("-") || baseModel.length < 5) return [];
  let bestVendorLen = 0;
  const vendorScored = windows
    .map((w) => {
      const tags = windowModelTags(w).map(normModelToken).filter((t) => t && t !== "auto");
      let best = 0;
      for (const tag of tags) {
        if ((tag === baseModel || tag.endsWith(`-${baseModel}`)) && tag.length > best) best = tag.length;
      }
      if (best > bestVendorLen) bestVendorLen = best;
      return { w, best };
    })
    .filter((x) => x.best > 0);
  return bestVendorLen > 0
    ? vendorScored.filter((x) => x.best === bestVendorLen).map((x) => x.w)
    : [];
}

function windowIdOf(w, idx) {
  return String(w?.id ?? w?.label ?? w?.name ?? idx);
}

function remainingNum(w) {
  const used = w?.usedPct ?? w?.used ?? 0;
  const rem = w?.remainingPct ?? w?.remaining ?? (100 - used);
  const r = Number(rem);
  return Number.isFinite(r) ? r : 100;
}

function pickTightest(windows, now) {
  if (!windows.length) return null;
  const live = windows.filter((w) => {
    const resetAt = w?.resetAt ?? w?.resets_at ?? null;
    return !resetAt || resetAt > now;
  });
  const pool = live.length ? live : windows;
  return pool.reduce((best, cur) => (remainingNum(cur) < remainingNum(best) ? cur : best), pool[0]);
}

export function matchSessionPool(providers, session = null, now = Date.now()) {
  const list = Array.isArray(providers) ? providers.filter(Boolean) : [];
  const activeProviderId = detectProvider(list, session);
  const activeWindowKeys = new Set();
  if (!activeProviderId) {
    return { activeProviderId: null, activeWindowKeys, highlight: null, orderedProviders: [...list] };
  }
  const provider = list.find((p) => providerIdOf(p) === activeProviderId) ?? null;
  if (!provider) {
    return { activeProviderId, activeWindowKeys, highlight: null, orderedProviders: [...list] };
  }
  const pid = providerIdOf(provider);
  const orderedWindows = Array.isArray(provider.windows) ? [...provider.windows] : [];
  let highlight = null;
  if (provider.state === "ok" && orderedWindows.length > 0) {
    const matched = matchWindowsByModel(orderedWindows, session?.model);
    let selectedWindows = matched;
    if (!selectedWindows.length) {
      // Only fall back to general (all-models) windows; never highlight an unrelated model-scoped pool.
      const general = orderedWindows.filter((w) => windowModelTags(w).length === 0);
      const tightest = general.length ? pickTightest(general, now) : null;
      if (tightest) selectedWindows = [tightest];
    }
    const selectedSet = new Set(selectedWindows);
    orderedWindows.forEach((w, idx) => {
      if (selectedSet.has(w)) activeWindowKeys.add(`${pid}:${windowIdOf(w, idx)}`);
    });
    const highlightWin = pickTightest(selectedWindows, now) ?? selectedWindows[0] ?? null;
    const providerCopy = {
      ...provider,
      windows: [
        ...orderedWindows.filter((w) => selectedSet.has(w)),
        ...orderedWindows.filter((w) => !selectedSet.has(w)),
      ],
    };
    if (highlightWin) {
      highlight = {
        provider: providerCopy,
        window: highlightWin,
        modelLabel: session?.model || provider.plan || session?.app || provider.name,
      };
    }
    const orderedProviders = [providerCopy, ...list.filter((p) => p !== provider)];
    return { activeProviderId, activeWindowKeys, highlight, orderedProviders };
  }
  const orderedProviders = [provider, ...list.filter((p) => p !== provider)];
  return { activeProviderId, activeWindowKeys, highlight: null, orderedProviders };
}
