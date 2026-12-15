// ob-switcher: Obsidian's quick switcher for Herdr (a popup at the top, 660 x 0.72, `popover`).
// Type to find a session tab or space (fuzzy matching); Enter goes there, or hand off to Full Search
// (terminal screens, history & transcripts) via the Full Search row or Cmd/Ctrl+Enter.
// Empty query: Recent visits, then Bookmarks, then every other tab. Modes (modes.js is the rule set):
// Sessions (default), Views (sidebar views only), Commands (Vaultr and Herdr commands; ctrl-shift-p,
// or ">" typed in any mode), Notes (ctrl-shift-n, or "[[" typed in any mode), and Move (ctrl-shift-m: move the
// active tab). Tab cycles Sessions, Views, Commands, Notes.
// Notes (notes.js): the vault's notes, newest first; Enter pastes a [[link]] to the chosen note into the terminal
// the switcher opened over, without submitting it (copied instead when there is none).
//
// Keys: ↑/↓ (PgUp/PgDn) move, Enter open, Shift+Enter create a tab named like the query,
// Ctrl/Cmd+Enter run Full Search for the query in ob-search (or open to the right for terminal rows),
// Tab cycles the modes (Shift+Tab backwards), Esc closes.
// Commands (ob-switcher.<cmd>, the test path; no keyboard in tests):
//   mode:<go|views|commands|notes|move>  query:<text>  down  up  enter  close
//   create (= Shift+Enter)  open-right (= Ctrl+Enter)  tab (= Tab)

import { View, div } from "gpui-kit";
import { v_flex, h_flex, InputState, Input, ScrollHandle, Scrollbar } from "gpui-base";
import {
  props, run, closeOverlay, nextCommand, shared, spaces, panes, agents, terminals, layout, layouts, settings, commands, keys,
  home, window as appWindow, appHome, exec, readTextFile, notify,
} from "herdr";
import {
  S, tc, alpha, icon, programIcon, avatar, statusMark, highlight, machineLabel, tabLabel, paneLabelOf, liveTitleOf,
  provider, bookmarks, VIEWS, findNode, current, chordParts, kbd,
  normHidden, isSpaceHidden, isTabHidden, patchHidden, updateHidden, getHidden, parentAddrOf,
  terminalsByAddress, agentAttention, effectiveStatus, tabAttention, spaceAttention, getDismissed,
  lsGet, lsSet, withRenderSnapshot,
} from "./kit.js";
import { commandRows, VAULTR_COMMANDS } from "./commands.js";
import { switcherFuzzy } from "./fuzzy_match.js";
import { sessionTitles, bestTitle } from "./titles.js";
import { MODES, nextMode, placeholder, headerLabel, tabHint, modeForQuery, queryForMode, bodyOf, allowsRow, isPrefixMode } from "./modes.js";
import { loadNotes, noteRows, pasteInto } from "./notes.js";

const ROW_H = 34;
const HEAD_H = 28;
const MAX_RECENT = 10;

const q = (s) => `“${s}”`;

export default class Switcher extends View {
  init(_p, cx) {
    const m = props()?.mode;
    this.mode = ["move", "views", "commands", "notes"].includes(m) ? m : "go";
    // The mode a ">" came from (Everything or Views): deleting the ">" goes back there.
    this.base = this.mode === "views" ? "views" : "go";
    this.query = "";
    this.at = 0;
    this.width = 0;
    this.recent = lsGet("recent", []).filter((k) => typeof k === "string");
    this.scroll = ScrollHandle.new();
    this.handle = cx.focus_handle();
    this.keysSig = "";
    // Notes mode. The terminal a link goes to is the one that had the keyboard when the switcher opened over it.
    // The vault is listed once, the first time Notes is shown: this.notes is null until then, { root, files, error }.
    this.target = current().terminal ?? null;
    this.notes = null;
    this.noteCache = null;
    const wanted = new Promise((start) => { this.wantNotes = start; });
    cx.spawn(async (cx) => {
      await wanted;
      this.notes = await loadNotes({ exec, readTextFile, appHome: appHome(), home: home() });
      cx.notify();
    });
    const hasBindKeys = typeof cx.bind_keys === "function";
    this.bindKeys(cx);
    // One input per mode (an InputState's placeholder is fixed); a mode change swaps them, keeping the text.
    this.inputs = {};
    for (const m of ["go", "views", "commands", "move", "notes"]) {
      const inp = InputState.new({ placeholder: placeholder(m) });
      inp.on("change", (_e, cx) => { if (this.input !== inp) return; this.typed(inp.value()); this.reveal(); cx.notify(); });
      if (!hasBindKeys) {
        inp.on("submit", (_e, cx) => {
          // Shift/Ctrl+Enter are handled in on_key_down (which runs first and stops the event); this
          // guard covers an Input that submits on them anyway.
          if (this.input !== inp || Date.now() - (this.modEnterAt ?? 0) < 200) return;
          this.accept(cx, "open");
        });
      }
      this.inputs[m] = inp;
    }
    this.input = this.inputs[this.mode];
    if (m === "commands") { this.query = ">"; this.input.set_value(">"); }
    if (m === "notes") { this.query = "[["; this.input.set_value("[["); this.wantNotes(); }
    // If another ob-switcher overlay is already open (e.g. opened via mod.open:ob-switcher), ask it to close.
    const myOverlay = props()?.overlay;
    if (myOverlay) run(`ob-switcher.dedupe:${myOverlay}`);
    this.input.focus();
    cx.timer.after(60, () => this.input.focus());
    cx.spawn(async (cx) => {
      for (;;) {
        const c = await nextCommand();
        try { this.command(c, cx); } catch (e) { console.log(`ob-switcher: ${c} failed: ${e?.stack ?? e}`); }
        cx.notify();
      }
    });
  }

  bindKeys(cx) {
    if (typeof cx.bind_keys !== "function") return;
    cx.bind_keys([
      { keystroke: "escape", action: "ob_switcher.escape", context: "ObSwitcher" },
      { keystroke: "down", action: "ob_switcher.down", context: "ObSwitcher" },
      { keystroke: "up", action: "ob_switcher.up", context: "ObSwitcher" },
      { keystroke: "ctrl-n", action: "ob_switcher.down", context: "ObSwitcher" },
      { keystroke: "ctrl-p", action: "ob_switcher.up", context: "ObSwitcher" },
      { keystroke: "pagedown", action: "ob_switcher.pagedown", context: "ObSwitcher" },
      { keystroke: "pageup", action: "ob_switcher.pageup", context: "ObSwitcher" },
      { keystroke: "tab", action: "ob_switcher.tab", context: "ObSwitcher" },
      { keystroke: "shift-tab", action: "ob_switcher.shift_tab", context: "ObSwitcher" },
      { keystroke: "enter", action: "ob_switcher.open", context: "ObSwitcher" },
      { keystroke: "shift-enter", action: "ob_switcher.create", context: "ObSwitcher" },
      { keystroke: "ctrl-enter", action: "ob_switcher.right", context: "ObSwitcher" },
      { keystroke: "cmd-enter", action: "ob_switcher.right", context: "ObSwitcher" },
    ]);
  }

  close() { closeOverlay(props()?.overlay); }

  command(c, cx) {
    const s = String(c ?? "");
    const i = s.indexOf(":");
    const verb = i < 0 ? s : s.slice(0, i);
    const arg = i < 0 ? "" : s.slice(i + 1);
    if (verb === "close") return this.close();
    if (verb === "dedupe") { if (arg && arg !== props()?.overlay) this.close(); return; }
    if (verb === "focus") return this.input.focus();
    if (verb === "mode") {
      if (arg === "move") this.setMode("move");
      else if (MODES.includes(arg)) this.select(arg);
      return;
    }
    // set_value fires no "change": run the typing rule here, so "query:>zen" enters Commands like typing it does.
    if (verb === "query") { this.input.set_value(arg); this.typed(arg); this.reveal(); return; }
    if (verb === "down") return this.move(1);
    if (verb === "up") return this.move(-1);
    if (verb === "enter") return this.accept(cx, "open");
    if (verb === "create") return this.accept(cx, "create");
    if (verb === "open-right") return this.accept(cx, "right");
    if (verb === "tab") return this.cycleMode();
    if (verb === "state") {
      // Test hook (test/e2e): items currently listed by the switcher (including matched context).
      const rows = this.rows().filter((r) => r.item).map((r) => ({
        key: r.item.key, kind: r.item.kind, label: r.item.label, context: r.item.context ?? null,
      }));
      console.log(`ob-switcher: state ${JSON.stringify({ mode: this.mode, query: this.query, rows })}`);
      return;
    }
  }

  // The query changed by typing: a leading ">" enters Commands, deleting it returns to the base mode.
  typed(text) {
    const next = modeForQuery(this.mode, this.base, text);
    this.base = next.base;
    this.query = text;
    if (next.mode !== this.mode) this.setMode(next.mode, text);
    this.at = this.firstPick();
  }
  // Show `m` (Everything, Views, Commands or Move) with the text it should carry.
  setMode(m, text = this.query) {
    this.mode = m;
    this.query = text;
    if (m === "notes") this.wantNotes();
    const next = this.inputs[m];
    if (next && next !== this.input) {
      this.input = next;
      next.set_value(text);
      this.input.focus();
    } else if (next && next.value() !== text) next.set_value(text);
    this.at = this.firstPick();
    this.reveal();
  }
  // Select a mode from Tab, the header or a command: Commands and Notes keep the mode they came from as their base.
  select(m) {
    if (m === this.mode) return;
    if (isPrefixMode(m) && !isPrefixMode(this.mode)) this.base = this.mode;
    if (!isPrefixMode(m) && isPrefixMode(this.mode)) this.base = m;
    this.setMode(m, queryForMode(m, this.query));
  }
  // Tab (step 1) or Shift+Tab (step -1).
  cycleMode(step = 1) {
    if (this.mode === "move") return;
    this.select(nextMode(this.mode, step));
  }

  // ---------------------------------------------------------------- data
  // Everything the switcher can go to, as items:
  // { key, kind, label, context, words, status, here, bookmarked, settled, terminal (address: Ctrl+Enter
  //   keeps it on the right), lead: () => element, go: () => void, disabled, hint, quiet, create }
  model() {
    const sp = spaces() ?? [];
    const ps = panes() ?? [];
    const ag = agents() ?? [];
    const terms = terminals() ?? [];
    const cur = current();
    const bms = bookmarks();
    const isBm = (kind, id) => bms.some((b) => b.kind === kind && b.id === id);
    const where = new Map(); // terminal address -> { space, tab }
    const tabById = new Map();
    for (const s of sp) for (const tb of s.tabs ?? []) tabById.set(tb.id, { space: s, tab: tb });
    for (const p of ps) if (p.terminal && tabById.has(p.tab)) where.set(p.terminal, tabById.get(p.tab));
    const tabText = (tb) => tabLabel(tb, ps);
    const ctxOf = (s) => (s ? `${machineLabel(s.machine)} / ${s.name}` : "");
    // The session titles each tab holds (its panes', agents' and terminals' titles, plus provider session names).
    const titles = sessionTitles(new Map([...where].map(([addr, w]) => [addr, w.tab.id])), { agents: ag, terminals: terms, sessions: provider.sessions(), panes: ps, home: home() });
    const h = normHidden(shared("ob.hidden") ?? getHidden());
    const tmap = terminalsByAddress(terms);
    const dis = getDismissed();
    const items = [];

    for (const s of sp) {
      for (const tb of s.tabs ?? []) {
        const mine = ps.filter((p) => p.tab === tb.id);
        const lead = mine.find((p) => p.program?.agent) ?? mine.find((p) => p.focused) ?? mine[0];
        const progs = [...new Set(mine.map((p) => p.program?.name).filter(Boolean))];
        const hidden = isTabHidden(h, tb, s);
        items.push({
          key: `tab:${tb.id}`, kind: "tab", label: tabText(tb), context: ctxOf(s), words: progs.join(" "), titles: titles.get(tb.id) ?? [],
          status: tabAttention(tb, ps, tmap, dis), here: tb.id === cur.tab?.id, bookmarked: isBm("tab", tb.id), hidden, settled: hidden,
          lead: () => (lead?.program ? programIcon(lead.program, S.icon) : icon("tab", S.icon)),
          go: () => {
            if (hidden) {
              updateHidden((raw) => {
                let cur = patchHidden(raw, "machine", s.machine, false);
                cur = patchHidden(cur, "space", s.id, false);
                return patchHidden(cur, "tab", tb.id, false);
              });
              if (tb.settled) run("tab.unsettle", { id: tb.id });
            }
            run("space.select", { id: s.id });
            run("tab.select", { id: tb.id });
          },
        });
      }
      const spaceHidden = isSpaceHidden(h, s);
      items.push({
        key: `space:${s.id}`, kind: "space", label: s.name, context: `${machineLabel(s.machine)} · space · ${(s.tabs ?? []).length} tab${(s.tabs ?? []).length === 1 ? "" : "s"}`,
        words: "space", status: spaceAttention(s, ps, tmap, dis), here: s.id === cur.space?.id, bookmarked: isBm("space", s.id), hidden: spaceHidden,
        lead: () => avatar(s, 16),
        go: () => {
          if (spaceHidden) {
            updateHidden((raw) => {
              let cur = patchHidden(raw, "machine", s.machine, false);
              return patchHidden(cur, "space", s.id, false);
            });
          }
          run("space.select", { id: s.id });
        },
      });
    }

    for (const a of ag) {
      const w = where.get(a.address);
      const tl = w ? tabText(w.tab) : a.tab_name ?? "";
      const agentLabel = paneLabelOf(w?.pane ?? a);
      items.push({
        key: `agent:${a.address}`, kind: "agent", label: agentLabel !== "Terminal" ? agentLabel : (a.program?.name || a.app || "agent"),
        context: `${a.program?.name ?? "agent"} · ${w ? ctxOf(w.space) : a.space_name ?? ""} / ${tl}`, words: `agent ${a.app ?? ""} ${tl}`,
        status: agentAttention(a, tmap, dis), bookmarked: isBm("terminal", a.address), terminal: a.address,
        lead: () => programIcon(a.program, S.icon), go: () => run("agent.focus", { terminal: a.address }),
      });
    }

    // Sub-agents: hc child terminals, provider runs and sub-agents.
    const parentText = (addr) => { const w = where.get(addr); return w ? tabText(w.tab) : addr ?? "?"; };
    for (const t of terms) {
      const parentAddr = parentAddrOf(t);
      if (!parentAddr || parentAddr === t?.address || t.state !== "live") continue;
      const rawSt = typeof t.status === "string" ? t.status : t.status?.state ?? null;
      items.push({
        key: `child:${t.address}`, kind: "child", label: t.name || t.program?.name || liveTitleOf(t) || t.address,
        context: `subagent of ${parentText(parentAddr)}`, words: `subagent ${t.program?.name ?? ""}`,
        status: effectiveStatus(rawSt, t.address, tmap), terminal: t.address, bookmarked: isBm("terminal", t.address),
        lead: () => programIcon(t.program, S.icon), go: () => run("terminal.peek", { terminal: t.address }),
      });
    }
    const liveRec = new Map();
    for (const t of terms) for (const [id, rec] of Object.entries(t?.records ?? {})) liveRec.set(`${t.address}#${id}`, rec);
    for (const sub of provider.subagents()) {
      const pName = provider.of(sub)?.name ?? sub.provider ?? "";
      if (sub.kind === "run") {
        const chain = (sub.steps ?? []).map((st) => st.agent).filter(Boolean);
        const label = chain.length > 3 ? `workflow · ${chain.length} agents` : chain.join(" → ") || sub.title || `run ${sub.short ?? sub.id ?? ""}`;
        const task = sub.steps?.[0]?.task ?? "";
        items.push({
          key: `run:${sub.key}`, kind: "run", label, context: `subagent of ${sub.parent ? parentText(sub.parent) : `unattached · ${machineLabel(sub.machine)}`}`,
          words: `subagent ${pName} ${task} ${sub.short ?? ""}`, status: sub.live ? "working" : sub.state, bookmarked: isBm("run", sub.key) || isBm("run", sub.id),
          lead: () => icon("subagents", S.icon), go: () => run(`ob-tabs.open:ob-outline@run:${sub.key}`),
        });
      } else {
        const rec = liveRec.get(`${sub.parent}#${sub.id}`);
        const live = rec ? rec.state === "working" || rec.state === "blocked" : Boolean(sub.live);
        items.push({
          key: `sub:${sub.key}`, kind: "agent", label: sub.title || sub.desc || sub.type || "Sub-agent", context: `subagent of ${parentText(sub.parent)}${sub.type ? ` · ${sub.type}` : ""}`,
          words: `subagent ${pName} ${sub.type ?? ""}`, status: live ? "working" : "ok",
          lead: () => icon("bot", S.icon), go: () => run(`ob-tabs.open:ob-outline@run:${sub.key}`),
        });
      }
    }

    // Sidebar views of this layout.
    const root = layout();
    for (const [id, v] of Object.entries(VIEWS)) {
      const node = findNode(root, id);
      if (!node) continue;
      items.push({
        key: `view:${id}`, kind: "view", route: `ob-tabs.open:${id}`, label: `View: ${v.title}`, context: "sidebar", words: "view panel sidebar",
        hidden: Boolean(node.hidden),
        lead: () => icon(v.icon, S.icon), go: () => run(`ob-tabs.open:${id}`),
      });
    }

    // Commands (Vaultr actions for Command Palette and Everything mode).
    for (const c of VAULTR_COMMANDS) {
      items.push({
        key: `cmd:${c.route}`, kind: "command", route: c.route, label: c.label,
        context: c.context, words: `${c.route} ${c.words}`,
        lead: () => icon(c.icon, S.icon), go: () => run(c.route),
      });
    }

    // Bookmarks whose target is gone still show (dimmed) so they can be found and removed.
    const byKey = new Map(items.map((it) => [it.key, it]));
    const bmItems = [];
    for (const b of bms) {
      const k = b.kind === "tab" ? `tab:${b.id}` : b.kind === "space" ? `space:${b.id}` : b.kind === "run" ? (byKey.has(`run:${b.id}`) ? `run:${b.id}` : `run:${provider.subagents().find((r) => r.kind === "run" && r.id === b.id)?.key}`)
        : byKey.has(`agent:${b.id}`) ? `agent:${b.id}` : `child:${b.id}`;
      const it = byKey.get(k);
      bmItems.push(it ?? { key: `bm:${b.kind}:${b.id}`, kind: "gone", label: b.label || b.id, context: `bookmark · ${b.kind} · gone`, disabled: true, hint: "gone", lead: () => icon("bookmark", S.icon) });
    }
    return { items, byKey, bmItems, cur };
  }

  // ---------------------------------------------------------------- rows
  // rows: [{ head }, { item, hits }]; picks: indexes of selectable rows.
  rows() {
    if (this.mode === "notes") return this.noteRows();
    const { items, byKey, bmItems, cur } = this.model();
    const query = this.query.trim();
    const out = [];
    if (this.mode === "move") return this.moveRows(cur, query);
    if (this.mode === "commands") {
      // Vaultr's commands and Herdr's app commands (commands.js), one list. Each row runs its route.
      const cmdText = bodyOf(query);
      const vaultr = items.filter((it) => it.route && it.kind === "command");
      const platform = appWindow()?.platform ?? "linux";
      const curLayout = shared("layout") || "vaultr";
      const scored = commandRows({
        vaultr, herdr: commands(), keys: keys(), query: cmdText, layout: curLayout, platform, layouts: layouts(), match: switcherFuzzy,
      })
        .map((r) => ({
          ...r,
          item: {
            ...r.item,
            lead: r.item.lead ?? (() => icon("terminal", S.icon)),
            go: () => run(r.item.route),
          },
        }));
      return scored.length ? scored : [{ head: `No commands matching “${cmdText}”` }];
    }
    const pool = items.filter((it) => allowsRow(this.mode, it));
    if (!query) {
      if (this.mode === "views") { for (const it of pool) out.push({ item: it }); return out; }
      const recent = this.recentItems(byKey, cur).filter((it) => allowsRow(this.mode, it));
      const used = new Set();
      if (recent.length) { out.push({ head: "Recent" }); for (const it of recent) { out.push({ item: it }); used.add(it.key); } }
      const bm = bmItems.filter((it) => allowsRow(this.mode, it) && !used.has(it.key));
      if (bm.length) { out.push({ head: "Bookmarks" }); for (const it of bm) { out.push({ item: it }); used.add(it.key); } }
      const tabs = items.filter((it) => it.kind === "tab" && !used.has(it.key) && !it.here);
      if (tabs.length) { out.push({ head: "Tabs" }); for (const it of tabs) out.push({ item: it }); }
      return out;
    }
    const rank = this.recencyRank(byKey, cur);
    const scored = [];
    for (const it of pool) {
      const title = switcherFuzzy(query, it.label);
      // A session title the tab holds: the row shows that title as its context.
      const via = title || !it.titles?.length ? null : bestTitle(query, it.titles, switcherFuzzy);
      const more = title || via ? null : switcherFuzzy(query, `${it.label} ${it.context ?? ""} ${it.words ?? ""}`);
      let best = title;
      if (!best && via) best = { score: via.score - 4, hits: [] };
      if (!best && more) best = { score: more.score - 4, hits: [] };
      if (!best) continue;
      // Hidden tabs and where you already are sink a little; bookmarks rise a little.
      const adj = (it.here ? -2 : 0) + (it.hidden || it.settled ? -1 : 0) + (it.bookmarked ? 1 : 0);
      const row = via && !title ? { ...it, context: [via.title, it.context].filter(Boolean).join(" · ") } : it;
      scored.push({ item: row, hits: best.hits, score: best.score + adj, r: rank.get(it.key) ?? 999 });
    }
    scored.sort((a, b) => Math.round(b.score) - Math.round(a.score) || a.r - b.r || b.score - a.score);
    for (const s of scored) out.push(s);
    if (this.mode === "go") {
      const m = cur.space;
      const fullSearch = {
        key: "search:full", kind: "search", label: `Search terminal contents for ${q(query)}`,
        context: "Full search · screens, history & transcripts",
        lead: () => icon("search", S.icon),
        go: () => run(`ob-tabs.open:ob-search@q:${query}`),
      };
      out.push({ head: scored.length ? "Full search" : "No session matches" });
      out.push({ item: fullSearch });
      out.push({ head: "Create" });
      out.push({ item: { key: "create:tab", kind: "create", label: `Create tab ${q(query)} here`, context: m ? `in ${m.name}` : "", lead: () => icon("plus", S.icon), go: () => run("tab.new", { name: query, ...(m ? { space: m.id } : {}) }), create: "tab" } });
      out.push({ item: { key: "create:space", kind: "create", label: `Create space ${q(query)}`, context: machineLabel(m?.machine ?? null), lead: () => icon("folder-plus", S.icon), go: () => run("space.new", { name: query, machine: m?.machine ?? "" }), create: "space" } });
    }
    return out;
  }

  // Notes mode: the vault's notes matching the text after "[[". rows() runs several times per key press, so the
  // ranked list is kept until the text or the listing changes.
  noteRows() {
    const n = this.notes;
    if (!n) return [{ head: "Listing the vault…" }];
    if (n.error) return [{ head: n.error }];
    const text = bodyOf(this.query);
    const c = this.noteCache;
    if (c && c.text === text && c.files === n.files) return c.rows;
    const found = noteRows({ files: n.files, query: text, match: switcherFuzzy })
      .map((r) => ({ ...r, item: { ...r.item, lead: () => icon("file-text", S.icon) } }));
    const rows = found.length ? found : [{ head: `No notes matching ${q(text)}` }];
    this.noteCache = { text, files: n.files, rows };
    return rows;
  }
  // The chosen note's link goes into the prompt of the terminal the switcher opened over (not submitted); with no
  // terminal there, it is copied. Closing the popup ends its tasks, so it closes only once the paste is done.
  link(it, cx) {
    const terminal = this.target;
    cx.spawn(async (cx) => {
      try {
        if (terminal) await pasteInto(terminal, it.link, { cx, run });
        else {
          cx.write_to_clipboard(it.link);
          notify({ title: "Copied the link", body: `${it.link}: no terminal to paste it into`, level: "info", timeout: 3000 });
        }
      } catch (e) {
        notify({ title: "Quick switcher", body: String(e?.message ?? e), level: "error" });
      } finally {
        this.close();
      }
    });
  }

  // Recent: the visits in ob.history (newest first) and this switcher's own picks, max 10.
  recentKeys(byKey, cur) {
    const h = shared("ob.history");
    const entries = Array.isArray(h?.entries) ? [...h.entries].sort((a, b) => (b?.at ?? 0) - (a?.at ?? 0)) : [];
    const keys = [];
    const add = (k) => { if (k && byKey.has(k) && !keys.includes(k) && k !== `tab:${cur.tab?.id}`) keys.push(k); };
    for (const e of entries) add(e?.tab ? `tab:${e.tab}` : e?.space ? `space:${e.space}` : null);
    for (const k of this.recent) add(k);
    return keys;
  }
  recentItems(byKey, cur) { return this.recentKeys(byKey, cur).slice(0, MAX_RECENT).map((k) => byKey.get(k)); }
  recencyRank(byKey, cur) {
    const m = new Map();
    this.recentKeys(byKey, cur).forEach((k, i) => m.set(k, i));
    return m;
  }

  // Move mode: reorder the active tab in its space; other spaces are listed but Herdr has no
  // command to move a tab between spaces, so they are disabled with that hint.
  moveRows(cur, query) {
    const out = [];
    const space = cur.space;
    const tab = cur.tab;
    if (!space || !tab) { out.push({ head: "No tab to move" }); return out; }
    const tabs = space.tabs ?? [];
    const pos = tabs.findIndex((x) => x.id === tab.id) + 1; // 1 = first (tab.move's index)
    const n = tabs.length;
    const mv = (label, index, ic, enabled) => ({
      key: `move:${label}`, kind: "move", label, context: enabled ? `position ${index} of ${n}` : "already there",
      disabled: !enabled, lead: () => icon(ic, S.icon), go: () => run("tab.move", { id: tab.id, index }),
    });
    const here = [
      mv("Move left", Math.max(1, pos - 1), "arrow-left", pos > 1),
      mv("Move right", Math.min(n, pos + 1), "arrow-right", pos < n),
      mv("Move to the start", 1, "chevron-left", pos > 1),
      mv("Move to the end", n, "chevron-right", pos < n),
    ];
    const others = (spaces() ?? []).filter((s) => s.id !== space.id).map((s) => ({
      key: `move-to:${s.id}`, kind: "space", label: s.name, context: machineLabel(s.machine), disabled: true,
      hint: "Herdr can't move tabs between spaces yet", quiet: true, lead: () => avatar(s, 16),
    }));
    const match = (it) => {
      if (!query) return { item: it, hits: [] };
      const f = switcherFuzzy(query, it.label);
      return f ? { item: it, hits: f.hits, score: f.score } : null;
    };
    const a = here.map(match).filter(Boolean);
    const b = others.map(match).filter(Boolean).sort((x, y) => (y.score ?? 0) - (x.score ?? 0));
    if (a.length) { out.push({ head: `In ${space.name}` }); out.push(...a); }
    if (b.length) { out.push({ head: "Other spaces · Herdr can't move tabs between spaces yet" }); out.push(...b); }
    return out;
  }

  // ---------------------------------------------------------------- cursor
  picks(rows) { return rows.map((r, i) => (r.item && !r.item.disabled ? i : -1)).filter((i) => i >= 0); }
  firstPick() { return 0; }
  move(d) {
    const rows = this.rows();
    const picks = this.picks(rows);
    if (!picks.length) return;
    this.at = Math.max(0, Math.min(picks.length - 1, this.at + d));
    this.reveal(rows);
  }
  reveal(rows) {
    const r = rows ?? this.rows();
    const picks = this.picks(r);
    const idx = picks[Math.min(this.at, picks.length - 1)];
    if (idx == null) return;
    // A row that opens a group is shown with its title.
    this.scroll.scroll_to_item(idx > 0 && r[idx - 1]?.head ? idx - 1 : idx);
  }

  accept(cx, how) {
    const rows = this.rows();
    const picks = this.picks(rows);
    const qText = this.query.trim();
    let it = rows[picks[Math.min(this.at, picks.length - 1)]]?.item;
    if (how === "create" && this.mode === "go" && qText) it = rows.find((r) => r.item?.create === "tab")?.item ?? it;
    if (how === "right" && this.mode === "go" && !it?.terminal) {
      this.close();
      run(qText ? `ob-tabs.open:ob-search@q:${qText}` : "ob-tabs.open:ob-search");
      return;
    }
    if (it?.kind === "note") return this.link(it, cx);
    if (!it || it.disabled || !it.go) return;
    if (!it.create && it.kind !== "move" && it.kind !== "search") {
      this.recent = [it.key, ...this.recent.filter((k) => k !== it.key)].slice(0, 30);
      lsSet("recent", this.recent);
    }
    this.close();
    if (how === "right" && it.terminal) run("terminal.keep", { terminal: it.terminal, place: "right" });
    else it.go(how);
  }

  onKey(e, cx) {
    const k = e.key;
    const m = e.modifiers ?? {};
    if (k === "escape") { cx.stop_propagation(); return this.close(); }
    if (k === "down" || (k === "n" && m.control && !m.shift)) this.move(1);
    else if (k === "up" || (k === "p" && m.control && !m.shift)) this.move(-1);
    else if (k === "pagedown") this.move(8);
    else if (k === "pageup") this.move(-8);
    else if (k === "tab" && !m.control && !m.alt) { if (this.mode !== "move") this.cycleMode(m.shift ? -1 : 1); }
    else if (k === "enter" && m.shift) { this.modEnterAt = Date.now(); this.accept(cx, "create"); }
    else if (k === "enter" && (m.control || m.platform)) { this.modEnterAt = Date.now(); this.accept(cx, "right"); }
    else return;
    cx.stop_propagation();
    cx.notify();
  }

  // ---------------------------------------------------------------- render
  render(cx) {
    return withRenderSnapshot(() => {
      const t = tc();
      let sig = "";
      try { sig = JSON.stringify(keys()); } catch { sig = ""; }
      if (sig !== this.keysSig) {
        const first = this.keysSig === "";
        this.keysSig = sig;
        if (!first) cx.timer.after(0, (cx) => this.bindKeys(cx));
      }
      const rows = this.rows();
      const picks = this.picks(rows);
      this.at = Math.max(0, Math.min(this.at, picks.length - 1));
      const sel = picks[this.at];
      const zoom = settings().zoom || 1;
      let vh = 900;
      try { vh = globalThis.window?.viewport_size?.()?.height ?? vh; } catch { /* no window */ }
      // The popup may be 72% of the window tall; the list gets what the input and footer leave.
      const listMax = Math.max(4 * ROW_H, Math.floor((vh * 0.72) / zoom) - 56 - 40 - (this.mode === "move" ? 34 : 0) - 8);
      const contentH = rows.reduce((h, r) => h + (r.head ? HEAD_H : ROW_H), 8);
      const listH = Math.min(listMax, contentH);
      const tab = current().tab;
      const tabName = tab ? tabLabel(tab, panes() ?? []) : "";
      return v_flex().id("root").key_context("ObSwitcher").track_focus(this.handle).w_full().min_h(0).bg(t.popover).text_color(t.foreground)
        .on_size_change((s, cx) => { const w = s.width / zoom; if (Math.abs(w - this.width) > 1) { this.width = w; cx.notify(); } })
        .on_action("ob_switcher.escape", () => this.close())
        .on_action("ob_switcher.down", (_e, cx) => { this.move(1); cx.notify(); })
        .on_action("ob_switcher.up", (_e, cx) => { this.move(-1); cx.notify(); })
        .on_action("ob_switcher.pagedown", (_e, cx) => { this.move(8); cx.notify(); })
        .on_action("ob_switcher.pageup", (_e, cx) => { this.move(-8); cx.notify(); })
        .on_action("ob_switcher.tab", (_e, cx) => { if (this.mode !== "move") { this.cycleMode(1); cx.notify(); } })
        .on_action("ob_switcher.shift_tab", (_e, cx) => { if (this.mode !== "move") { this.cycleMode(-1); cx.notify(); } })
        .on_action("ob_switcher.open", (_e, cx) => this.accept(cx, "open"))
        .on_action("ob_switcher.create", (_e, cx) => this.accept(cx, "create"))
        .on_action("ob_switcher.right", (_e, cx) => this.accept(cx, "right"))
        .on_key_down((e, cx) => this.onKey(e, cx))
        .when(this.mode === "move", (el) => el.child(h_flex().h(34).flex_none().px(16).pt(10).gap(8).items_center()
          .child(icon("move", S.iconSm, t.muted))
          .child(div().min_w(0).truncate().text_size(S.textLg - 1).font_semibold().child(`Move ${q(tabName)} to…`))))
        .child(h_flex().h(56).flex_none().px(16).gap(10).items_center().border_b(1).border_color(t.border)
          .child(icon(this.mode === "views" ? "layers" : this.mode === "commands" ? "terminal" : this.mode === "move" ? "move" : this.mode === "notes" ? "file-text" : "search", S.icon + 2, t.dim))
          .child(div().flex_1().min_w(0).child(Input.new(this.input).h(36).text_size(S.textLg + 1).text_color(t.foreground)))
          .when(this.mode !== "move", (el) => el.child(this.modeControl(t))))
        .child(rows.length
          ? div().relative().flex_none().h(listH)
            .child(v_flex().id("sw-list").size_full().overflow_y_scroll().track_scroll(this.scroll).px(6).py(4)
              .children(rows.map((r, i) => (r.head ? this.head(t, r.head, i) : this.row(t, r, i, i === sel)))))
            .child(Scrollbar.vertical("sw-list").absolute().inset_0())
          : this.empty(t))
        .child(this.footer(t));
    });
  }

  // The mode control: one segment per mode, the current one lit; a click selects that mode.
  modeControl(t) {
    return h_flex().id("sw-mode").flex_none().h(24).p(2).gap(2).rounded(S.radius).items_center().bg(t.raised)
      .children(MODES.map((m) => {
        const on = m === this.mode;
        return h_flex().id(`sw-mode-${m}`).flex_none().h(20).px(8).rounded(4).items_center()
          .text_size(S.textXs).font_medium().cursor_pointer()
          .when(on, (el) => el.bg(t.selected).text_color(t.foreground))
          .when(!on, (el) => el.text_color(t.muted).hover((s) => s.bg(t.hover).text_color(t.foreground)))
          .tooltip(on ? `${headerLabel(m)} (current)` : `Switch to ${headerLabel(m)}`)
          .on_click((_e, cx) => { this.select(m); cx.notify(); })
          .child(headerLabel(m));
      }));
  }

  head(t, text, i) {
    return h_flex().id(`sw-h-${i}`).flex_none().h(HEAD_H).px(10).pt(8).items_center().text_size(S.textXs).font_semibold().text_color(t.dim).child(text);
  }

  row(t, r, i, on) {
    const it = r.item;
    const narrow = this.width > 0 && this.width < 480;
    const labelColor = it.disabled ? t.dim : t.foreground;
    const label = r.hits?.length ? highlight(it.label, r.hits, labelColor) : div().min_w(0).truncate().text_color(labelColor).child(it.label);
    return h_flex().id(`sw-r-${i}`).flex_none().h(ROW_H).px(10).gap(10).items_center().rounded(S.radiusLg).text_size(S.text)
      .when(on, (el) => el.bg(t.selected))
      .when(!on && !it.disabled, (el) => el.hover((s) => s.bg(t.hover)))
      .when(!it.disabled, (el) => el.cursor_pointer().on_click((_e, cx) => {
        const picks = this.picks(this.rows());
        const at = picks.indexOf(i);
        if (at >= 0) { this.at = at; this.accept(cx, "open"); }
      }))
      .when(Boolean(it.hint), (el) => el.tooltip(it.hint))
      .child(h_flex().size(18).flex_none().items_center().justify_center().when(Boolean(it.disabled), (el) => el.opacity(0.5)).child(it.lead ? it.lead() : div()))
      .child(h_flex().flex_1().min_w(0).gap(8).items_center().overflow_hidden()
        .child(h_flex().flex_shrink(0).max_w(narrow ? 220 : 380).min_w(0).overflow_hidden().child(label))
        .when(Boolean(it.bookmarked), (el) => el.child(icon("bookmark", S.iconXs, t.accent)))
        .when(Boolean(it.context) && !narrow, (el) => el.child(div().flex_1().min_w(0).truncate().text_size(S.textSm).text_color(t.dim).child(it.context)))
        .when(Boolean(it.hidden || it.settled), (el) => el.child(div().flex_none().text_size(S.textXs).text_color(t.dim).child("hidden"))))
      .when(Boolean(it.chord), (el) => el.child(kbd(it.chord)))
      .when(Boolean(it.disabled && it.hint && !it.quiet), (el) => el.child(div().flex_none().text_size(S.textXs).text_color(t.dim).child(it.hint)))
      .when(it.status != null, (el) => el.child(statusMark(it.status)))
      .when(on, (el) => el.child(h_flex().flex_none().h(18).px(5).rounded(4).items_center().border_1().border_color(t.input).bg(t.raised)
        .text_size(S.textXs).text_color(t.muted).child("↵")));
  }

  empty(t) {
    const text = this.mode === "move" ? "Nothing to move here." : this.mode === "views" ? `No view matches ${q(this.query)}.` : this.mode === "commands" ? `No commands matching ${q(bodyOf(this.query))}.` : "Nothing yet: no tabs or spaces to show.";
    return v_flex().flex_none().py(28).gap(6).items_center()
      .child(icon(this.mode === "views" ? "layers" : this.mode === "commands" ? "terminal" : "search", 24, t.dim))
      .child(div().text_size(S.textSm).text_color(t.muted).child(text));
  }

  footer(t) {
    const key = (k) => h_flex().flex_none().h(16).min_w(16).px(4).rounded(3).items_center().justify_center()
      .border_1().border_color(t.input).bg(t.raised).text_size(10).font_medium().text_color(t.muted).child(k);
    const hint = (keysList, text) => h_flex().flex_none().gap(4).items_center().child(h_flex().gap(2).children(keysList.map(key))).child(div().text_color(t.dim).child(text));
    const mod = appWindow()?.platform === "macos" ? (chordParts("cmd")[0] ?? "⌘") : (chordParts("ctrl")[0] ?? "Ctrl");
    const items = this.mode === "move"
      ? [hint(["↑", "↓"], "to navigate"), hint(["↵"], "to move"), hint(["esc"], "to dismiss")]
      : [
        hint(["↑", "↓"], "to navigate"), hint(["↵"], this.mode === "commands" ? "to run" : this.mode === "notes" ? "to link" : "to open"),
        ...(this.mode === "go" ? [hint([mod, "↵"], "full search"), hint(["⇧", "↵"], "to create")] : []),
        hint(["tab"], tabHint(this.mode)), hint(["esc"], "to dismiss"),
      ];
    return h_flex().h(40).flex_none().px(16).gap(14).items_center().border_t(1).border_color(t.border).text_size(S.textXs)
      .bg(alpha(t.background, 0.35)).overflow_hidden().children(items);
  }
}
