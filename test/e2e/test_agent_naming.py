"""Agent naming, end to end: how agent terminals are named across Sessions, Agents, Outline (All), Graph and the quick
switcher (including switcher search context).

Cases:
  A  agent with no session record, title "🟢 0: 0" -> program name, never "0: 0"
  B  agent with no session record, title "🟢 someone: /fixture/u" -> program name, never "someone: /fixture/u"
  C  control: agent with no session record, title "🛠️ Refactor Engine" -> "Refactor Engine"
  D  agent WITH a session record (D1 session+title, D2 session without title, D3 transcript+title, D4 transcript
     without title), title "🟢 someone: Work" -> session title when present, else program name, never "someone: Work"
  E  hc child terminal (parent set) with title "🟢 0: 0" and no name -> never "0: 0" in Outline, Graph or switcher
  S  control: shell tab in /usr/share -> still found in the quick switcher by its folder title ("share")
"""
import json
import os
import shutil
import tempfile
import time

from .harness import E2ECase

ESC_AGENT_FMT = "printf '\\033]7501;state={state}:app=claude\\007\\033]2;{title}\\007'; {tail}"


def _extract_terminal(stdout):
    data = json.loads(stdout[stdout.index("{"):])
    return data.get("terminal") or data.get("address") or data.get("id")


def _term_addr(tab):
    t = tab["terminals"][0]
    return t.get("terminal") or t.get("address") or t.get("id")


class AgentNaming(E2ECase):
    """All five naming cases (A to E) plus shell control in one fixture space, checked across all five panels."""

    def setUp(self):
        super().setUp()
        self.scratch = tempfile.mkdtemp(prefix="vaultr-e2e-naming-")
        self.fake_claude = os.path.join(self.scratch, "claude")
        shutil.copy("/bin/sleep", self.fake_claude)
        os.chmod(self.fake_claude, 0o755)
        self.spawned_children = []
        self.addCleanup(self._cleanup_naming)

    def _cleanup_naming(self):
        for addr in self.spawned_children:
            self.app.run("hc", "kill", addr, check=False)
        self.app.close_overlays()
        self.app.fresh_space()
        shutil.rmtree(self.scratch, ignore_errors=True)

    def _hc_json(self, *args):
        out = self.app.run("hc", *args).stdout
        return json.loads(out[out.index("{"):])

    def _new_tab(self, folder="/tmp", name=None):
        args = ["tab.new", "--folder", folder]
        if name:
            args += ["--name", name]
        before = {t["id"] for t in self.app.tabs()}
        self.app.do(*args)
        tabs = self.app.wait(lambda: (lambda ts: ts if len(ts) > len(before) else None)(self.app.tabs()), "new tab")
        tab = next(t for t in tabs if t["id"] not in before)
        return tab["id"], _term_addr(tab)

    def _wait_fg_pid(self, addr, prog_name="claude", timeout=10.0):
        def ready():
            info = self._hc_json("get", addr, "--json")
            fg = info.get("foreground") or {}
            if fg.get("pid") and prog_name in str(fg.get("command") or fg.get("name") or ""):
                return fg["pid"]
            return None
        return self.app.wait(ready, f"{addr} foreground {prog_name} pid", timeout, 0.2)

    def _emit_agent(self, addr, title, state="idle", with_fake_proc=False):
        tail = f"exec {self.fake_claude} 600" if with_fake_proc else "exec sleep 600"
        cmd = ESC_AGENT_FMT.format(state=state, title=title, tail=tail)
        self.app.run("hc", "send", addr, cmd)
        self.app.wait(
            lambda: (self._hc_json("get", addr, "--json").get("title") or "").find(title[-4:]) >= 0,
            f"{addr} title to include {title[-4:]!r}",
            8.0,
            0.2,
        )

    def _write_session(self, fake_home, pid, sid, name=None, with_transcript=False, cwd="/tmp"):
        sess_dir = os.path.join(fake_home, ".claude", "sessions")
        os.makedirs(sess_dir, exist_ok=True)
        body = {"sessionId": sid, "cwd": cwd}
        if name is not None:
            body["name"] = name
        with open(os.path.join(sess_dir, f"{pid}.json"), "w", encoding="utf-8") as f:
            json.dump(body, f)
        if with_transcript:
            proj_dir = os.path.join(fake_home, ".claude", "projects", "e2e-proj")
            os.makedirs(proj_dir, exist_ok=True)
            tx = os.path.join(proj_dir, f"{sid}.jsonl")
            rec = {"type": "user", "message": {"role": "user", "content": "hello"}}
            with open(tx, "w", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")

    def _sessions_state(self):
        return json.loads(self.app.hook("ob-sessions.state", "ob-sessions: state "))

    def _agents_state(self):
        return json.loads(self.app.hook("ob-agents.state", "ob-agents: state "))

    def _outline_state(self):
        return json.loads(self.app.hook("ob-outline.state", "ob-outline: state "))

    def _graph_state(self):
        return json.loads(self.app.hook("ob-graph.state", "ob-graph: state "))

    def _switcher_query(self, query):
        if "ob-switcher" not in self.app.overlays():
            self.app.do("ob-tabs.switcher:go")
            self.app.wait(lambda: "ob-switcher" in self.app.overlays(), "switcher to open")
        self.app.do(f"ob-switcher.query:{query}")
        time.sleep(0.12)
        return json.loads(self.app.hook("ob-switcher.state", "ob-switcher: state "))

    def test_cases_a_through_e_across_all_five_panels_and_switcher_context(self):
        """cases A to E plus shell folder control | Sessions, Agents, Outline (All), Graph and quick switcher (labels and search context) obey agnostic agent naming rules"""
        fake_home = self.app.info.get("fake_home")
        self.assertTrue(fake_home and os.path.isdir(fake_home), f"driver start must report fake_home (got {fake_home!r})")

        # Clean any stale session files from earlier tests in fake_home.
        claude_dir = os.path.join(fake_home, ".claude")
        if os.path.isdir(claude_dir):
            shutil.rmtree(claude_dir, ignore_errors=True)

        # Shell control tab (tab 0 in the suite's space): cd /usr/share so fish sets folder title.
        shell_tab = self.app.tabs()[0]
        shell_addr = _term_addr(shell_tab)
        self.app.do("tab.rename", "--id", shell_tab["id"], "--name", "releaser")
        self.app.run("hc", "send", shell_addr, "cd /usr/share")
        time.sleep(0.4)

        # Create tabs for A, B, C, D1, D2, D3, D4.
        tabs = {}
        for key in ("A", "B", "C", "D1", "D2", "D3", "D4"):
            tid, addr = self._new_tab("/tmp")
            tabs[key] = (tid, addr)

        # A, B, C: no session record.
        self._emit_agent(tabs["A"][1], "🟢 0: 0")
        self._emit_agent(tabs["B"][1], "🟢 someone: /fixture/u")
        self._emit_agent(tabs["C"][1], "🛠️ Refactor Engine")

        # D1..D4: backed by a fake claude process + session records (+ transcripts for D3, D4).
        for key in ("D1", "D2", "D3", "D4"):
            self._emit_agent(tabs[key][1], "🟢 someone: Work", with_fake_proc=True)
        pids = {k: self._wait_fg_pid(tabs[k][1], "claude") for k in ("D1", "D2", "D3", "D4")}
        self._write_session(fake_home, pids["D1"], "sess-d1", name="Billing Audit", with_transcript=False)
        self._write_session(fake_home, pids["D2"], "sess-d2", name=None, with_transcript=False)
        self._write_session(fake_home, pids["D3"], "sess-d3", name="Ledger Sync", with_transcript=True)
        self._write_session(fake_home, pids["D4"], "sess-d4", name=None, with_transcript=True)

        # Case E: background hc child terminal with parent=A, title "🟢 0: 0", and no name.
        e_res = self._hc_json(
            "run", "--bg", "--parent", tabs["A"][1], "--json", "--",
            "sh", "-c", "printf '\\033]7501;state=working:app=claude\\007\\033]2;🟢 0: 0\\007'; exec sleep 600",
        )
        e_addr = e_res["address"]
        self.spawned_children.append(e_addr)
        self.app.wait(
            lambda: "0: 0" in (self._hc_json("get", e_addr, "--json").get("title") or ""),
            "child E title to settle",
            8.0,
            0.2,
        )

        # Refresh feed and wait until all four D1..D4 terminals have session records in shared ob.subagents.
        want_addrs = {tabs[k][1] for k in ("D1", "D2", "D3", "D4")}

        def feed_ready():
            self.app.do("ob-feed.refresh")
            sub = self.app.shared("ob.subagents") or {}
            terms = sub.get("terms") or {}
            return want_addrs.issubset(set(terms.keys()))

        self.app.wait(feed_ready, "ob-feed to publish session records for D1..D4", 20.0, 0.5)

        expected = {
            "A": "Claude Code",
            "B": "Claude Code",
            "C": "Refactor Engine",
            "D1": "Billing Audit",
            "D2": "Claude Code",
            "D3": "Ledger Sync",
            "D4": "Claude Code",
        }
        forbidden_substrings = ("0: 0", "someone: /fixture/u", "someone: Work")

        # ---- 1. Sessions panel ----
        self.app.do("ob-tabs.open:ob-sessions")
        self.app.do("ob-sessions.expand-all")
        sess = self.app.wait(
            lambda: (lambda s: s if all(any(r.get("address") == tabs[k][1] for r in s["rows"]) for k in expected) else None)(self._sessions_state()),
            "Sessions to list all fixture tabs",
            10.0,
            0.3,
        )
        by_addr = {r["address"]: r for r in sess["rows"] if r.get("address")}
        for k, want in expected.items():
            row = by_addr[tabs[k][1]]
            self.assertEqual(row["label"], want, f"Sessions case {k}: got {row}")
            for bad in forbidden_substrings:
                self.assertNotIn(bad, row["label"], f"Sessions case {k} leaked {bad!r}")
                self.assertNotIn(bad, row.get("secondary") or "", f"Sessions case {k} secondary leaked {bad!r}")

        # ---- 2. Agents panel ----
        self.app.do("ob-tabs.open:ob-agents")
        ag = self.app.wait(
            lambda: (lambda s: s if all(any(r.get("address") == tabs[k][1] for r in s["rows"]) for k in expected) else None)(self._agents_state()),
            "Agents to list all fixture agents",
            10.0,
            0.3,
        )
        ag_by_addr = {r["address"]: r for r in ag["rows"]}
        for k, want in expected.items():
            row = ag_by_addr[tabs[k][1]]
            self.assertEqual(row["detail"], want, f"Agents case {k}: got {row}")
            for bad in forbidden_substrings:
                self.assertNotIn(bad, f"{row['name']} {row.get('more') or ''} {row['detail']}", f"Agents case {k} leaked {bad!r}")

        # ---- 3. Outline (All scope) ----
        self.app.do("ob-tabs.open:ob-outline")
        self.app.do("ob-outline.scope:all")
        self.app.do("ob-outline.live-only:off")
        out = self.app.wait(
            lambda: (lambda s: s if any(c.get("address") == e_addr for c in s["children"]) else None)(self._outline_state()),
            "Outline (All) to show child E",
            10.0,
            0.3,
        )
        parents_by_addr = {p["address"]: p["label"] for p in out["parents"] if p.get("address")}
        for k, want in expected.items():
            if tabs[k][1] in parents_by_addr:
                self.assertEqual(parents_by_addr[tabs[k][1]], f"e2e / {want}", f"Outline parent case {k}")
        e_out = next(c for c in out["children"] if c["address"] == e_addr)
        self.assertNotIn("0: 0", e_out["label"], f"Outline child E leaked '0: 0': {e_out}")
        self.assertEqual(e_out["label"], "Claude Code", f"Outline child E label: {e_out}")

        # ---- 4. Graph (Global, Active off) ----
        self.app.do("ob-tabs.open:ob-graph")
        self.app.do("ob-graph.mode:global")
        self.app.do("ob-graph.active:off")
        gr = self.app.wait(
            lambda: (lambda s: s if any(n.get("address") == e_addr for n in s["nodes"]) else None)(self._graph_state()),
            "Graph to show child E",
            10.0,
            0.3,
        )
        g_by_addr = {n["address"]: n for n in gr["nodes"] if n.get("address")}
        for k, want in expected.items():
            self.assertEqual(g_by_addr[tabs[k][1]]["label"], want, f"Graph case {k}: {g_by_addr[tabs[k][1]]}")
        e_gr = g_by_addr[e_addr]
        self.assertNotIn("0: 0", e_gr["label"], f"Graph child E leaked '0: 0': {e_gr}")

        # ---- 5. Quick switcher (labels AND search context) ----
        try:
            # Queries "0: 0" and "someone" must NOT match A, B, D1..D4 or E via raw terminal title.
            for q in ("0: 0", "someone"):
                sw = self._switcher_query(q)
                tab_or_child = [r for r in sw["rows"] if r["kind"] in ("tab", "agent", "child")]
                self.assertEqual(tab_or_child, [], f"Switcher query {q!r} leaked raw terminal title rows: {tab_or_child}")
                for r in sw["rows"]:
                    self.assertNotIn("0: 0", r.get("context") or "", f"Switcher context leaked '0: 0' on {q!r}: {r}")
                    self.assertNotIn("someone", r.get("context") or "", f"Switcher context leaked 'someone' on {q!r}: {r}")

            # Query "Refactor" must still find C.
            sw_c = self._switcher_query("Refactor")
            c_rows = [r for r in sw_c["rows"] if r["key"] == f"tab:{tabs['C'][0]}"]
            self.assertTrue(c_rows, f"Switcher query 'Refactor' did not find case C: {sw_c['rows']}")
            self.assertEqual(c_rows[0]["label"], "Refactor Engine")

            # Query "Billing" must still find D1.
            sw_d1 = self._switcher_query("Billing")
            d1_rows = [r for r in sw_d1["rows"] if r["key"] == f"tab:{tabs['D1'][0]}"]
            self.assertTrue(d1_rows, f"Switcher query 'Billing' did not find case D1: {sw_d1['rows']}")
            self.assertEqual(d1_rows[0]["label"], "Billing Audit")

            # Query "share" must still find the shell tab by its folder title.
            sw_sh = self._switcher_query("share")
            sh_rows = [r for r in sw_sh["rows"] if r["key"] == f"tab:{shell_tab['id']}"]
            self.assertTrue(sh_rows, f"Switcher query 'share' did not find shell tab: {sw_sh['rows']}")
        finally:
            self.app.close_overlays()
