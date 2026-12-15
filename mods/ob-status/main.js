// ob-status: the status bar of the obsidian layout (26 px, chrome, top hairline).
// Right-aligned agent attention overview, scanner error alert, and zoom indicator.
//
// Clicks: the agent overview opens Agents; zoom resets zoom.
// Commands (ob-status.<cmd>): refresh, copy-cwd, agents, zoom-reset

import { View, div } from "gpui-kit";
import { h_flex } from "gpui-base";
import { agents, panes, spaces, terminals, run, nextCommand, settings, notify, shared } from "herdr";
import {
  S, tc, icon, statusMark, normStatus, current, place, copyText,
  mainAgents, placedTerminals, machineOf, machineLabel, ago, feed,
  terminalsByAddress, agentAttention, attentionCounts, getDismissed,
  normHidden, isMachineHidden, isSpaceHidden, isTabHidden, getHidden,
  isLogoShown, locateCommand, withRenderSnapshot,
} from "./kit.js";
import { statusLayout } from "./fit.js";

const ORDER = ["blocked", "working", "done", "idle"];
const LABEL = {
  blocked: (n) => `${n} ${n === 1 ? "needs you" : "need you"}`,
  working: (n) => `${n} working`,
  done: (n) => `${n} done`,
  idle: (n) => `${n} idle`,
};

export default class Status extends View {
  init(_p, cx) {
    this.width = 0;
    cx.spawn(async (cx) => {
      for (;;) {
        const c = String(await nextCommand());
        try { this.command(c, cx); } catch (e) { console.log(`ob-status: ${c} failed: ${e?.message ?? e}`); }
        try { cx.notify(); } catch { return; }
      }
    });
  }

  cwd() {
    const c = current();
    return c.cwd || (c.space ? place(c.space, panes()) : "");
  }

  snapshot() {
    const ps = panes();
    const tmap = terminalsByAddress(terminals());
    const dis = getDismissed();
    const h = normHidden(shared("ob.hidden") ?? getHidden());
    const spList = spaces();
    const spMap = new Map(spList.map((s) => [s.id, s]));
    const tbMap = new Map(spList.flatMap((s) => (s.tabs ?? []).map((tb) => [tb.id, { tab: tb, space: s }])));
    const visibleStatuses = mainAgents(agents(), placedTerminals(ps))
      .map((a) => ({ a, att: agentAttention(a, tmap, dis) }))
      .filter(({ a, att }) => {
        if (normStatus(att) === "blocked") return true;
        const tabId = a.tab ?? ps.find((p) => p.pane === a.pane || (p.terminal && p.terminal === a.address))?.tab;
        const match = tabId ? tbMap.get(tabId) : null;
        const sp = match?.space ?? (a.space ? spMap.get(a.space) : null);
        const tb = match?.tab;
        const m = sp ? sp.machine : (a.machine ?? machineOf(a.address));
        if (isMachineHidden(h, m)) return false;
        if (isSpaceHidden(h, sp)) return false;
        if (isTabHidden(h, tb, sp)) return false;
        return true;
      })
      .map(({ att }) => att);
    return {
      zoomPct: Math.round((settings().zoom ?? 1) * 100),
      counts: attentionCounts(visibleStatuses),
      logoShown: Boolean(isLogoShown(shared("ob.settings"))),
      feedError: feed()?.scriptError ?? null,
    };
  }

  command(c, cx) {
    if (locateCommand(c)) return;
    if (c === "refresh") return; // the loop re-renders
    if (c === "copy-cwd") this.copyCwd(cx);
    else if (c === "agents") run("ob-tabs.open:ob-agents");
    else if (c === "zoom-reset") run("app.zoom_reset");
    else if (c === "state") console.log(`ob-status: state ${JSON.stringify(this.snapshot())}`);
  }

  copyCwd(cx) {
    const path = this.cwd();
    if (!path) return;
    copyText(cx, path);
    notify({ title: "Copied path", body: path, level: "info", timeout: 1500 });
  }

  render(_cx) {
    return withRenderSnapshot(() => {
      const t = tc();
      const zoom = settings().zoom ?? 1;
      const zoomPct = Math.round(zoom * 100);

      // Filter counted agents using the same visible-agent rule as ob-agents so counts match 1:1.
      const ps = panes();
      const tmap = terminalsByAddress(terminals());
      const dis = getDismissed();
      const h = normHidden(shared("ob.hidden") ?? getHidden());
      const spList = spaces();
      const spMap = new Map(spList.map((s) => [s.id, s]));
      const tbMap = new Map(spList.flatMap((s) => (s.tabs ?? []).map((tb) => [tb.id, { tab: tb, space: s }])));
      const visibleStatuses = mainAgents(agents(), placedTerminals(ps))
        .map((a) => ({ a, att: agentAttention(a, tmap, dis) }))
        .filter(({ a, att }) => {
          if (normStatus(att) === "blocked") return true;
          const tabId = a.tab ?? ps.find((p) => p.pane === a.pane || (p.terminal && p.terminal === a.address))?.tab;
          const match = tabId ? tbMap.get(tabId) : null;
          const sp = match?.space ?? (a.space ? spMap.get(a.space) : null);
          const tb = match?.tab;
          const m = sp ? sp.machine : (a.machine ?? machineOf(a.address));
          if (isMachineHidden(h, m)) return false;
          if (isSpaceHidden(h, sp)) return false;
          if (isTabHidden(h, tb, sp)) return false;
          return true;
        })
        .map(({ att }) => att);
      const counts = attentionCounts(visibleStatuses);

      const present = ORDER.filter((s) => counts[s] > 0);
      const labels = Object.fromEntries(present.map((s) => [s, LABEL[s](counts[s])]));

      const f = feed();
      const bad = Object.entries(f?.machines ?? {}).filter(([, m]) => m && !m.ok);
      const why = [
        ...(f?.scriptError ? [f.scriptError] : []),
        ...bad.map(([k, m]) => `${machineLabel(k === "local" ? null : k)}: ${m.error ?? "scan failed"}${m.stale && m.at ? ` (showing data from ${ago(m.at)} ago)` : ""}`),
      ];

      const logoShown = isLogoShown();
      const fit = statusLayout({
        width: this.width,
        zoom,
        logoShown,
        present,
        counts,
        labels,
        hasAlert: why.length > 0,
        zoomPct,
      });
      const compact = fit.agentsMode === "compact";

      const agentsEl = present.length > 0
        ? h_flex().id("agents").h(20).min_w(0).flex_shrink(1).overflow_hidden()
          .px(fit.agentsPadX).gap(fit.agentsGap).items_center().rounded(S.radius).cursor_pointer()
          .hover((s) => s.bg(t.hover).text_color(t.foreground))
          .tooltip(compact ? `Open Agents — ${present.map((s) => labels[s]).join(", ")}` : "Open Agents")
          .on_click(() => run("ob-tabs.open:ob-agents"))
          .children(present.map((s) => h_flex().flex_none().gap(fit.itemGap).items_center()
            .when(s === "blocked", (e) => e.text_color(t.blocked).font_medium())
            .when(s === "working", (e) => e.text_color(t.foreground))
            .child(statusMark(s, 10))
            .child(compact ? String(counts[s]) : labels[s])))
        : div().id("agents-empty").min_w(0).flex_shrink(1).overflow_hidden()
          .text_color(t.dim).cursor_pointer()
          .tooltip("Open Agents — 0 active")
          .on_click(() => run("ob-tabs.open:ob-agents"))
          .child(compact ? "0" : "0 active");

      const rightItems = [agentsEl];
      if (why.length > 0) {
        rightItems.push(h_flex().id("feed-alert").flex_none().tooltip(why.join("\n")).child(icon("alert", S.iconXs, t.blocked)));
      }
      if (zoomPct !== 100) {
        rightItems.push(h_flex().id("zoom").flex_none().px(4).h(20).items_center().rounded(S.radius).cursor_pointer()
          .hover((s) => s.bg(t.hover).text_color(t.foreground)).tooltip("Zoom: click to reset to 100%")
          .on_click(() => run("app.zoom_reset")).child(`${zoomPct}%`));
      }
      const rightGroup = h_flex().id("status-right").min_w(0).flex_shrink(1).gap(fit.rightGap).items_center().children(rightItems);

      const items = [];
      if (fit.logoMode !== "none") {
        items.push(h_flex().id("vaultr-logo").h(20).px(5).gap(6).flex_none().items_center().rounded(S.radius).cursor_pointer()
          .hover((s) => s.bg(t.hover).text_color(t.foreground))
          .tooltip("Vaultr — click to toggle logo in Settings")
          .on_click(() => run("ob-tabs.settings:appearance"))
          .child(icon("vaultr", S.iconSm, t.muted))
          .when(fit.logoMode === "full", (e) => e.child(div().font_medium().child("Vaultr"))));
      }
      items.push(rightGroup);

      return h_flex().id("root").size_full().min_w(0).overflow_hidden().px(fit.padX).gap(fit.rootGap).items_center()
        .when(fit.logoMode !== "none", (e) => e.justify_between())
        .when(fit.logoMode === "none", (e) => e.justify_end())
        .bg(t.chrome).border_t(1).border_color(t.border).text_size(S.textXs).text_color(t.muted).whitespace_nowrap()
        .on_size_change((s, cx) => { if (Math.abs(s.width - this.width) > 1) { this.width = s.width; cx.notify(); } })
        .children(items);
    });
  }
}
