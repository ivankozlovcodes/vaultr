"""mods/ob-feed: the scanner and the status-row segment. main.js needs the app, so the checks on it read the source
(weak: no app here); the pure parts run under node."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from node_stub import call_module, local_imports

ROOT = home_guard.ROOT
MAIN = os.path.join(ROOT, "mods", "ob-feed", "main.js")
TICKER_AT = Path(ROOT, "mods", "ob-feed", "ticker_at.js")
KIT_DIR = Path(ROOT, "kit")
NODE = shutil.which("node")


def run_node(body):
    return call_module(TICKER_AT, "A", body)


def main_src():
    with open(MAIN, encoding="utf-8") as f:
        return f.read()


def render_src():
    src = main_src()
    return src[src.index("  render() {"):]


class ScriptError(unittest.TestCase):
    """Weak: with the provider scanner missing, tick() returns before publish(), so the payload never carries the error. The
    segment must also show the copy's own error, or a missing scanner shows nothing at all."""
    def test_render_falls_back_to_its_own_script_error(self):
        self.assertIn("f?.scriptError ?? this.scriptError", render_src())

    def test_publish_forwards_session_model(self):
        self.assertIn("model: str(info.model, 80)", main_src())

    def test_publish_and_scan_forward_scheduled_count(self):
        src = main_src()
        self.assertIn("info.scheduled", src)
        self.assertIn("scheduled", src[src.index("  scan(m, cx"):src.index("  publish(cx) {")])

    def test_scanner_resilience_guards_in_source(self):
        src = main_src()
        self.assertIn("SCAN_STUCK_MS", src)
        self.assertIn("feedFreshFor", src)
        init_body = src[src.index("  init("):src.index("  command(")]
        self.assertIn("try {", init_body)
        self.assertIn("this.tick(cx, false)", init_body)
        ticker_body = src[src.index("  tickerItems() {"):src.index("  // A click on a chip:")]
        self.assertIn("feedFreshFor(", ticker_body)


@unittest.skipUnless(NODE, "node is not installed")
class MainAgentAt(unittest.TestCase):
    """A working main Claude agent's ticker chip is dated by its last known activity, not by now: dated now, every main
    agent outranks every run and sub-agent and fills all TICKER_MAX chips."""
    def test_the_scans_updated_at_wins(self):
        self.assertEqual(run_node('return A.mainAgentAt({updatedAt: 500}, [{at: 900}], 10000);'), 500)

    def test_else_its_newest_touch(self):
        self.assertEqual(run_node('return A.mainAgentAt({}, [{at: 300}, {at: 700}, {at: null}], 10000);'), 700)

    def test_now_only_when_nothing_is_known(self):
        self.assertEqual(run_node('return A.mainAgentAt({}, undefined, 10000);'), 10000)
        self.assertEqual(run_node('return A.mainAgentAt(null, [], 10000);'), 10000)

    def test_main_js_dates_main_agents_with_it(self):
        src = main_src()
        self.assertIn('from "./ticker_at.js"', src)
        self.assertIn("mainAgentAt(", src)
        self.assertNotIn("at: Date.now(), tool: info.lastTool", src)

    def test_ticker_items_reads_via_provider(self):
        src = main_src()
        body = src[src.index("  tickerItems() {"):src.index("  // A click on a chip:")]
        self.assertIn("provider.subagents(", body)
        self.assertIn("provider.sessions(", body)
        self.assertNotIn("assembleScanner", src)
        self.assertNotIn("loadProviders", src)


def run_feed(body, state=None):
    folder = tempfile.mkdtemp(prefix="ob-feed-test-")
    try:
        for p in KIT_DIR.glob("*.js"):
            src = p.read_text(encoding="utf-8")
            if p.name == "kit.js":
                src = local_imports(src)
            (Path(folder) / p.name).write_text(src, encoding="utf-8")
        (Path(folder) / "ticker_at.js").write_text(TICKER_AT.read_text(encoding="utf-8"), encoding="utf-8")
        (Path(folder) / "main.js").write_text(local_imports(main_src()), encoding="utf-8")
        (Path(folder) / "gpui-kit.js").write_text(
            "export class View {}\n"
            "const el = () => new Proxy(() => el(), { get: () => el });\n"
            "export const div = el, svg = el, image = el;\n",
            encoding="utf-8",
        )
        (Path(folder) / "gpui-base.js").write_text(
            "const el = () => new Proxy(() => el(), { get: () => el });\n"
            "export const h_flex = el, v_flex = el;\n",
            encoding="utf-8",
        )
        (Path(folder) / "herdr.js").write_text(
            f"export const S = {json.dumps(state or {})};\n"
            "export const sharedMap = new Map(Object.entries(S.shared || {}));\n"
            "export const theme = () => ({});\n"
            "export const run = () => {};\n"
            "export const exec = async () => ({ code: 0, stdout: '' });\n"
            "export const openOverlay = () => {};\n"
            "export const closeOverlay = () => {};\n"
            "export const layout = () => ({});\n"
            "export const shared = (k) => sharedMap.get(k);\n"
            "export const setShared = (k, v) => sharedMap.set(k, v);\n"
            "export const keys = () => [];\n"
            "export const spaces = () => S.spaces || [];\n"
            "export const agents = () => S.agents || [];\n"
            "export const terminals = () => S.terminals || [];\n"
            "export const panes = () => S.panes || [];\n"
            "export const machines = () => S.machines || [];\n"
            "export const settings = () => ({});\n"
            "export const props = () => S.props || {};\n"
            "export const nextCommand = () => new Promise(() => {});\n"
            "export const focused = () => null;\n"
            "export const home = () => '/srv/home';\n"
            "export const appHome = () => '/app';\n"
            "export const readTextFile = async () => { throw new Error('ENOENT'); };\n"
            "export const window = () => ({ platform: 'linux' });\n",
            encoding="utf-8",
        )
        script = (
            f'import Feed from "{(Path(folder) / "main.js").as_uri()}";\n'
            f'import {{ provider }} from "{(Path(folder) / "kit.js").as_uri()}";\n'
            f'import {{ S, sharedMap }} from "{(Path(folder) / "herdr.js").as_uri()}";\n'
            f'const _emit = console.log.bind(console);\n'
            f'const r = await (async () => {{ {body} }})();\n'
            f'_emit(JSON.stringify(r));\n'
        )
        out = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
        if out.returncode != 0:
            raise AssertionError(out.stderr.strip() or "node failed")
        return json.loads(out.stdout)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


@unittest.skipUnless(NODE, "node is not installed")
class FeedBehavior(unittest.TestCase):
    def test_publish_gates_live_and_scheduled_on_fresh_and_ok(self):
        got = run_feed("""
            const f = new Feed();
            f.role = "scan";
            f.last = "";
            f.pubAt = 0;
            f.beatAt = 0;
            f.pending = false;
            f.providers = { alpha: { id: "alpha", name: "Alpha", noun: "worker", caps: ["title", "subagents"] } };
            f.scriptError = null;
            const makeData = (tag) => ({
                runs: [{ id: `run-${tag}`, provider: "alpha", live: true, state: "running" }],
                terms: {
                    t1: {
                        provider: "alpha",
                        scheduled: 2,
                        agents: [{ id: `sub-${tag}`, provider: "alpha", live: true, ended: false }],
                    },
                },
                touches: {},
            });
            f.res = {
                local: { ok: true, stale: false, at: 1000, ms: 5, error: null, data: makeData("ok") },
                boxFail: { ok: false, stale: false, at: 1000, ms: 5, error: "ssh failed", data: makeData("fail") },
                boxStale: { ok: true, stale: true, at: 1000, ms: 5, error: "Machine unavailable", data: makeData("stale") },
            };
            f.publish({});
            const pub = sharedMap.get("ob.subagents");
            return {
                runs: Object.fromEntries(pub.runs.map((r) => [r.key, { live: r.live, state: r.state }])),
                subs: Object.fromEntries(pub.subagents.map((s) => [s.key, s.live])),
                terms: Object.fromEntries(Object.entries(pub.terms).map(([k, v]) => [k, v.scheduled ?? 0])),
            };
        """)
        self.assertEqual(got, {
            "runs": {
                "local:run-ok": {"live": True, "state": "running"},
                "boxFail:run-fail": {"live": False, "state": "unknown"},
                "boxStale:run-stale": {"live": False, "state": "unknown"},
            },
            "subs": {
                "local:sub-ok": True,
                "boxFail:sub-fail": False,
                "boxStale:sub-stale": False,
            },
            "terms": {
                "t1": 2,
                "boxFail/t1": 0,
                "boxStale/t1": 0,
            },
        })

    def test_scan_watchdog_supersedes_stuck_scan_and_ignores_stale_completion(self):
        got = run_feed("""
            let now = 1_000_000;
            Date.now = () => now;
            const f = new Feed();
            const logs = [];
            console.log = (...a) => logs.push(a.join(" "));
            const pending = [];
            provider.scan = (m) => new Promise((resolve) => pending.push({ m, resolve }));
            const cx = {
                timer: { every: () => {} },
                spawn: (fn) => { fn(cx); },
                notify: () => {},
            };
            f.role = "scan";
            f.res = {};
            f.busy = new Map();
            f.scanGen = 0;
            f.last = "";
            f.pubAt = 0;
            f.beatAt = 0;
            f.pending = false;
            f.fixture = null;
            f.providers = {};
            f.ready = false;
            f.scriptError = null;

            // Start scan 1; a second non-forced call before SCAN_STUCK_MS is skipped.
            f.scan(null, cx);
            now += 10_000;
            f.scan(null, cx);
            const callsBeforeStuck = pending.length;

            // Past SCAN_STUCK_MS (60s): non-forced scan supersedes scan 1 and logs retry.
            now += 55_000;
            f.scan(null, cx);
            const callsAfterStuck = pending.length;

            // Force refresh supersedes scan 2 immediately even before SCAN_STUCK_MS.
            now += 1_000;
            f.command("refresh:local", cx);
            const callsAfterForce = pending.length;

            // Old scan 1 resolves with stale scheduled: 9 -> must be ignored and must not clear scan 3's busy entry.
            pending[0].resolve({ ok: true, ms: 1, data: { runs: [], terms: { t1: { provider: "alpha", scheduled: 9 } } } });
            await new Promise((r) => setTimeout(r, 10));
            const busyAfterOldResolve = f.busy.has("local");
            const resAfterOldResolve = f.res.local ?? null;

            // Current scan 3 resolves with scheduled: 0 -> applied and clears busy.
            pending[2].resolve({ ok: true, ms: 2, data: { runs: [], terms: { t1: { provider: "alpha", scheduled: 0 } } } });
            await new Promise((r) => setTimeout(r, 10));
            return {
                callsBeforeStuck,
                callsAfterStuck,
                callsAfterForce,
                stuckLogged: logs.some((l) => l.includes("stuck >60000ms, retrying")),
                busyAfterOldResolve,
                resAfterOldResolve,
                busyAfterFinalResolve: f.busy.has("local"),
                finalScheduled: f.res.local?.data?.terms?.t1?.scheduled ?? null,
            };
        """)
        self.assertEqual(got, {
            "callsBeforeStuck": 1,
            "callsAfterStuck": 2,
            "callsAfterForce": 3,
            "stuckLogged": True,
            "busyAfterOldResolve": True,
            "resAfterOldResolve": None,
            "busyAfterFinalResolve": False,
            "finalScheduled": 0,
        })

    def test_timer_tick_catches_errors_without_aborting_loop(self):
        got = run_feed("""
            const f = new Feed();
            const logs = [];
            console.log = (...a) => logs.push(a.join(" "));
            let timerFn = null;
            const origTick = f.tick.bind(f);
            let calls = 0;
            f.tick = (cx, all) => {
                calls++;
                if (calls === 2) throw new Error("boom");
                if (calls === 1) return;
                return origTick(cx, all);
            };
            const cx = {
                timer: { every: (_ms, fn) => { timerFn = fn; } },
                spawn: () => {},
                notify: () => {},
            };
            f.init({}, cx);
            let threw = false;
            try { timerFn(cx); } catch { threw = true; }
            return { threw, calls, logged: logs.some((l) => l.includes("tick failed: Error: boom")) };
        """, {"props": {"role": "scan"}})
        self.assertEqual(got, {"threw": False, "calls": 2, "logged": True})

    def test_ticker_items_skips_stale_subagents_but_keeps_fresh_ones(self):
        now = 1_800_000_000_000
        old = now - 5 * 3600 * 1000
        state = {
            "agents": [{"address": "t_main", "status": "working"}],
            "shared": {
                "ob.subagents": {
                    "v": 2,
                    "at": old,
                    "machines": {"local": {"ok": True, "at": old}},
                    "providers": {"alpha": {"id": "alpha", "name": "Alpha", "noun": "worker", "caps": ["title", "subagents"]}},
                    "terms": {"t_main": {"provider": "alpha", "title": "Main task"}},
                    "subagents": [
                        {"key": "local:s1", "machine": None, "parent": "t_main", "provider": "alpha", "id": "s1", "live": True, "ended": False},
                    ],
                    "runs": [],
                },
            },
        }
        got = run_feed(f"""
            Date.now = () => {now};
            const f = new Feed();
            const pausedKeys = f.tickerItems().map((x) => x.key);
            sharedMap.set("ob.subagents", {{
                ...sharedMap.get("ob.subagents"),
                at: {now - 5_000},
                machines: {{ local: {{ ok: true, at: {now - 5_000} }} }},
            }});
            const freshKeys = f.tickerItems().map((x) => x.key);
            return {{ pausedKeys, freshKeys }};
        """, state)
        self.assertEqual(got, {
            "pausedKeys": ["main:t_main"],
            "freshKeys": ["local:s1", "main:t_main"],
        })


if __name__ == "__main__":
    unittest.main()
