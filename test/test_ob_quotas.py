"""mods/ob-quotas: pure quota formatting/pool-matching (quotas.js under node) and generic panel wiring (main.js)."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import calendar
import json
import re
import shutil
import unittest
from pathlib import Path
from node_stub import call_module

ROOT = home_guard.ROOT
MOD = Path(ROOT, "mods", "ob-quotas")
QUOTAS_JS = MOD / "quotas.js"
MAIN_JS = MOD / "main.js"
MOD_JSON = MOD / "mod.json"
NODE = shutil.which("node")


def _read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def run_node(body, tz="UTC"):
    return call_module(QUOTAS_JS, "Q", body, env={"PATH": "/usr/bin:/bin:/usr/local/bin", "TZ": tz},
                       undefined_as_null=True)


def utc_ms(year, month, day, hour, minute=0):
    return calendar.timegm((year, month, day, hour, minute, 0)) * 1000


@unittest.skipUnless(NODE, "node is not installed: skipping quotas.js tests")
class QuotasJs(unittest.TestCase):
    def test_quota_level_thresholds(self):
        got = run_node("return [0, 10, 10.1, 25, 25.1, 100, null].map((x) => Q.quotaLevel(x));")
        self.assertEqual(got, ["over", "over", "busy", "busy", "ok", "ok", "ok"])

    def test_next_provider_read_preserves_last_ok_on_unknown(self):
        prev = {
            "id": "alpha",
            "state": "ok",
            "windows": [{"id": "5-hour", "label": "5-hour", "usedPct": 20, "remainingPct": 80}],
        }
        got = run_node(f"return Q.nextProviderRead({json.dumps(prev)}, {{state: 'unknown', error: 'timed out'}});")
        self.assertEqual(got["state"], "ok")
        self.assertEqual(got["windows"], prev["windows"])
        self.assertEqual(got["failed"], "timed out")

        recovered = run_node(f"return Q.nextProviderRead({json.dumps(got)}, {{id: 'alpha', state: 'ok', windows: []}});")
        self.assertNotIn("failed", recovered)

        signed_out = run_node(f"return Q.nextProviderRead({json.dumps(prev)}, {{state: 'signed-out'}});")
        self.assertEqual(signed_out, {"state": "signed-out"})

    def test_merge_machine_quotas_merges_by_id_and_handles_top_level_error(self):
        prev = {
            "at": 1000,
            "items": [
                {"id": "alpha", "name": "Alpha", "state": "ok", "windows": [{"id": "5-hour", "remainingPct": 70}]},
                {"id": "beta", "name": "Beta", "state": "ok", "windows": [{"id": "5-hour", "remainingPct": 90}]},
            ],
            "error": None,
        }
        fresh = {
            "at": 2000,
            "items": [
                {"id": "alpha", "name": "Alpha", "state": "unknown", "why": "bwrap error"},
                {"id": "beta", "name": "Beta", "state": "ok", "windows": [{"id": "5-hour", "remainingPct": 85}]},
            ],
        }
        merged = run_node(f"return Q.mergeMachineQuotas({json.dumps(prev)}, {json.dumps(fresh)});")
        self.assertEqual(merged["at"], 2000)
        self.assertEqual(merged["items"][0]["state"], "ok")
        self.assertEqual(merged["items"][0]["failed"], "bwrap error")
        self.assertEqual(merged["items"][1]["windows"][0]["remainingPct"], 85)

        errored = run_node(f"return Q.mergeMachineQuotas({json.dumps(prev)}, {{error: 'ssh down'}});")
        self.assertEqual(errored["at"], 1000)
        self.assertEqual(len(errored["items"]), 2)
        self.assertEqual(errored["error"], "ssh down")

        # When every incoming provider fails with state='unknown', keep previous timestamp (or null) so stale
        # windows are not stamped as fresh and retry cadence is preserved.
        all_failed = run_node(
            f"return Q.mergeMachineQuotas({json.dumps(prev)}, "
            "{at: 3000, items: ["
            "{id: 'alpha', name: 'Alpha', state: 'unknown', why: 'timed out'},"
            "{id: 'beta', name: 'Beta', state: 'unknown', why: 'timed out'}"
            "]});"
        )
        self.assertEqual(all_failed["at"], 1000)
        self.assertEqual(all_failed["items"][0]["state"], "ok")
        self.assertEqual(all_failed["items"][0]["failed"], "timed out")

        first_failed = run_node(
            "return Q.mergeMachineQuotas(null, "
            "{at: 3000, items: [{id: 'alpha', name: 'Alpha', state: 'unknown', why: 'timed out'}]});"
        )
        self.assertIsNone(first_failed["at"])
        self.assertEqual(first_failed["items"][0]["state"], "unknown")

    def test_quota_fetch_due_retries_after_failure_and_respects_seed_and_ttl(self):
        cases = run_node(
            "return ["
            "Q.quotaFetchDue({ seeded: true, entryAt: null, now: 1000 }),"
            "Q.quotaFetchDue({ busy: true, entryAt: null, now: 1000 }),"
            "Q.quotaFetchDue({ unavailable: true, entryAt: null, now: 1000 }),"
            "Q.quotaFetchDue({ failedAt: 1000, entryAt: 1000, now: 31000, ttl: 300000, retry: 60000 }),"
            "Q.quotaFetchDue({ failedAt: 1000, entryAt: 1000, now: 61000, ttl: 300000, retry: 60000 }),"
            "Q.quotaFetchDue({ failedAt: 0, entryAt: null, now: 1000, ttl: 300000, retry: 60000 }),"
            "Q.quotaFetchDue({ failedAt: 0, entryAt: 1000, now: 200000, ttl: 300000, retry: 60000 }),"
            "Q.quotaFetchDue({ failedAt: 0, entryAt: 1000, now: 301000, ttl: 300000, retry: 60000 })"
            "];"
        )
        self.assertEqual(cases, [False, False, False, False, True, True, False, True])

    def test_format_span_and_when(self):
        spans = run_node(
            "return [18*3600000 + 2*60000, 5*3600000, 42*60000, (3*24+4)*3600000, 0].map((x) => Q.formatSpan(x));"
        )
        self.assertEqual(spans, ["18h 2m", "5h", "42m", "3d 4h", "0m"])

        wed = utc_ms(2026, 11, 18, 6, 39)
        thu = utc_ms(2026, 11, 19, 12, 0)
        whens = run_node(f"return [Q.formatWhen({wed}), Q.formatWhen({thu})];", tz="UTC")
        self.assertEqual(whens, ["Wed 6:39am", "Thu 12pm"])

    def test_format_window_live_expired_and_text(self):
        now = utc_ms(2026, 11, 18, 5, 0)
        live_at = utc_ms(2026, 11, 18, 6, 39)
        live = run_node(
            f"return Q.formatWindow({{label: '5-hour', usedPct: 22.6, remainingPct: 77.4, resetAt: {live_at}}}, {now});",
            tz="UTC",
        )
        self.assertEqual(live["pctLeft"], 77)
        self.assertEqual(live["pctUsed"], 23)
        self.assertEqual(live["level"], "ok")
        self.assertFalse(live["expired"])
        self.assertEqual(live["subLabel"], "Refills in 1h 39m · Wed 6:39am · 23% used")

        expired = run_node(
            f"return Q.formatWindow({{label: '5-hour', usedPct: 95, remainingPct: 5, resetAt: {now - 1000}}}, {now});",
            tz="UTC",
        )
        self.assertEqual(expired["pctLeft"], 5)
        self.assertEqual(expired["level"], "over")
        self.assertTrue(expired["expired"])
        self.assertEqual(expired["subLabel"], "Refilled · refresh to update")

        text_reset = run_node(
            f"return Q.formatWindow({{label: 'Weekly', usedPct: 80, remainingPct: 20, resets: 'soon'}}, {now});"
        )
        self.assertEqual(text_reset["level"], "busy")
        self.assertEqual(text_reset["subLabel"], "Resets soon · 80% used")

        # Halfway decimals (21.5% used / 78.5% left) must sum to 100%, never 101%.
        half = run_node(
            f"return Q.formatWindow({{label: '20h', usedPct: 21.5, remainingPct: 78.5, resetAt: {live_at}}}, {now});",
            tz="UTC",
        )
        self.assertEqual(half["pctLeft"], 79)
        self.assertEqual(half["pctUsed"], 21)
        self.assertEqual(half["pctLeft"] + half["pctUsed"], 100)
        self.assertIn("21% used", half["subLabel"])

    def test_match_session_pool_uses_provider_and_generic_metadata(self):
        now = 1_700_000_000_000
        providers = [
            {
                "id": "other",
                "provider": "other",
                "name": "Other CLI",
                "state": "ok",
                "match": {"apps": ["other"], "bins": ["other"], "models": ["other-"]},
                "windows": [{"id": "5-hour", "label": "5-hour", "usedPct": 10, "remainingPct": 90, "resetAt": now + 3600_000}],
            },
            {
                "id": "alpha",
                "provider": "alpha",
                "name": "Alpha Runner",
                "state": "ok",
                "match": {"apps": ["alpha", "alpha-cli"], "bins": ["alpha"], "pkgTokens": ["@org/alpha"], "models": ["alpha-", "fast"]},
                "windows": [
                    {"id": "5-hour", "label": "5-hour", "usedPct": 20, "remainingPct": 80, "resetAt": now + 3600_000},
                    {"id": "weekly-all-models", "label": "Weekly (all models)", "usedPct": 45, "remainingPct": 55, "resetAt": now + 86400_000},
                    {"id": "weekly-fast", "label": "Weekly (Fast)", "usedPct": 15, "remainingPct": 85, "models": ["fast"], "resetAt": now + 86400_000},
                ],
            },
        ]
        # Match via provider.session().provider and model pool tag
        by_provider = run_node(
            f"const r = Q.matchSessionPool({json.dumps(providers)}, {{provider: 'alpha', model: 'alpha-fast-2'}}, {now});"
            "return { activeProviderId: r.activeProviderId, keys: [...r.activeWindowKeys], "
            "highlightWin: r.highlight?.window?.id, modelLabel: r.highlight?.modelLabel, "
            "providerOrder: r.orderedProviders.map(p => p.id), "
            "winOrder: r.orderedProviders[0].windows.map(w => w.id) };"
        )
        self.assertEqual(by_provider["activeProviderId"], "alpha")
        self.assertEqual(by_provider["keys"], ["alpha:weekly-fast"])
        self.assertEqual(by_provider["highlightWin"], "weekly-fast")
        self.assertEqual(by_provider["providerOrder"], ["alpha", "other"])
        self.assertEqual(by_provider["winOrder"], ["weekly-fast", "5-hour", "weekly-all-models"])

        # Match via match.models when session.provider is null, falling back to tightest live general window
        by_model = run_node(
            f"const r = Q.matchSessionPool({json.dumps(providers)}, {{model: 'alpha-pro-4'}}, {now});"
            "return { keys: [...r.activeWindowKeys], highlightWin: r.highlight?.window?.id };"
        )
        self.assertEqual(by_model["keys"], ["alpha:weekly-all-models"])
        self.assertEqual(by_model["highlightWin"], "weekly-all-models")

        # Match via argv wrapper unwrapping + pkgTokens
        by_argv = run_node(
            f"const r = Q.matchSessionPool({json.dumps(providers)}, {{argv: ['nice', '-n', '19', 'node', '/x/@org/alpha/cli.js']}}, {now});"
            "return { activeProviderId: r.activeProviderId, highlightWin: r.highlight?.window?.id };"
        )
        self.assertEqual(by_argv["activeProviderId"], "alpha")
        self.assertEqual(by_argv["highlightWin"], "weekly-all-models")

        # Non-agent shell session highlights nothing
        shell_res = run_node(
            f"const r = Q.matchSessionPool({json.dumps(providers)}, {{app: null, argv: ['zsh'], model: null}}, {now});"
            "return { activeProviderId: r.activeProviderId, highlight: r.highlight, providerOrder: r.orderedProviders.map(p => p.id) };"
        )
        self.assertIsNone(shell_res["activeProviderId"])
        self.assertIsNone(shell_res["highlight"])
        self.assertEqual(shell_res["providerOrder"], ["other", "alpha"])

    def test_match_session_pool_does_not_highlight_unrelated_model_pool_without_general_window(self):
        now = 1_700_000_000_000
        providers = [
            {
                "id": "other",
                "provider": "other",
                "name": "Other CLI",
                "state": "ok",
                "match": {"apps": ["other"], "bins": ["other"], "models": ["other-"]},
                "windows": [{"id": "5h", "label": "5h", "usedPct": 10, "remainingPct": 90, "resetAt": now + 3600_000}],
            },
            {
                "id": "multi",
                "provider": "multi",
                "name": "Multi CLI",
                "state": "ok",
                "match": {"apps": ["multi", "cli"], "bins": ["multi", "cli"], "models": ["multi-"]},
                "windows": [
                    {"id": "pro-next", "label": "Pro Next (20h)", "usedPct": 4, "remainingPct": 96,
                     "models": ["multi pro next", "multi-pro-next"], "resetAt": now + 3600_000},
                    {"id": "flash-next", "label": "Flash Next (20h)", "usedPct": 24, "remainingPct": 76,
                     "models": ["multi flash next", "multi-flash-next"], "resetAt": now + 1800_000},
                    {"id": "flash-std", "label": "Flash (20h)", "usedPct": 2, "remainingPct": 98,
                     "models": ["multi flash", "multi-flash"], "resetAt": now + 3600_000},
                    {"id": "flash-lite", "label": "Flash Lite (20h)", "usedPct": 0, "remainingPct": 100,
                     "models": ["multi flash lite", "multi-flash-lite"], "resetAt": now + 3600_000},
                    {"id": "third-party", "label": "Third-Party (20h)", "usedPct": 5, "remainingPct": 95,
                     "models": ["vendor modelx 5.2", "vendor-modelx-5.2"], "resetAt": now + 3600_000},
                ],
            },
        ]
        # Unknown, empty, router ("auto"), or unmatched model on a provider with ONLY model-scoped pools
        # must NOT falsely mark the tightest pool (flash-next) active.
        for model in (None, "", "auto", "unlisted-model-9"):
            with self.subTest(model=model):
                unknown = run_node(
                    f"const r = Q.matchSessionPool({json.dumps(providers)}, {{app: 'multi', model: {json.dumps(model)}}}, {now});"
                    "return { activeProviderId: r.activeProviderId, keys: [...r.activeWindowKeys], highlight: r.highlight, "
                    "providerOrder: r.orderedProviders.map(p => p.id), winOrder: r.orderedProviders[0].windows.map(w => w.id) };"
                )
                self.assertEqual(unknown["activeProviderId"], "multi")
                self.assertEqual(unknown["keys"], [])
                self.assertIsNone(unknown["highlight"])
                self.assertEqual(unknown["providerOrder"], ["multi", "other"])
                self.assertEqual(unknown["winOrder"], ["pro-next", "flash-next", "flash-std", "flash-lite", "third-party"])

        # Vendor-stripped model with effort/tier suffix matches third-party even when another pool has lower remaining %
        # and even when cached tags still include the vendor prefix only.
        for model in ("modelx-5.2-medium", "modelx-5.2-max", "Vendor ModelX 5.2 (Medium)"):
            with self.subTest(model=model):
                matched = run_node(
                    f"const r = Q.matchSessionPool({json.dumps(providers)}, {{app: 'cli', model: {json.dumps(model)}}}, {now});"
                    "return { keys: [...r.activeWindowKeys], highlightWin: r.highlight?.window?.id, "
                    "modelLabel: r.highlight?.modelLabel, firstWin: r.orderedProviders[0].windows[0].id };"
                )
                self.assertEqual(matched["keys"], ["multi:third-party"])
                self.assertEqual(matched["highlightWin"], "third-party")
                self.assertEqual(matched["modelLabel"], model)
                self.assertEqual(matched["firstWin"], "third-party")

        # More specific model tag ("multi-flash-lite") beats shorter prefix ("multi-flash").
        specific = run_node(
            f"const r = Q.matchSessionPool({json.dumps(providers)}, {{app: 'multi', model: 'multi-flash-lite-high'}}, {now});"
            "return { keys: [...r.activeWindowKeys], highlightWin: r.highlight?.window?.id };"
        )
        self.assertEqual(specific["keys"], ["multi:flash-lite"])
        self.assertEqual(specific["highlightWin"], "flash-lite")

    def test_match_session_pool_matches_dynamic_cli_ids_and_explicit_auto_only(self):
        now = 1_700_000_000_000
        providers = [
            {
                "id": "multi",
                "provider": "multi",
                "name": "Multi CLI",
                "state": "ok",
                "match": {"apps": ["multi", "cli"], "bins": ["multi", "cli"], "models": ["gemini-"]},
                "windows": [
                    {
                        "id": "pro-next",
                        "label": "Gemini Pro Next (20h)",
                        "usedPct": 5,
                        "remainingPct": 95,
                        "models": [
                            "gemini pro next",
                            "gemini-pro-next",
                            "gemini pro orchestrator",
                            "gemini-pro-orchestrator",
                            "auto",
                            "gemini-pro-coordinator",
                        ],
                        "resetAt": now + 3600_000,
                    },
                    {
                        "id": "flash",
                        "label": "Gemini Flash (20h)",
                        "usedPct": 2,
                        "remainingPct": 98,
                        "models": [
                            "gemini 4 starlight",
                            "gemini-4-starlight",
                            "starlight",
                            "starlight-l-tf-high",
                            "starlight-l-tf",
                        ],
                        "resetAt": now + 3600_000,
                    },
                    {
                        "id": "third-party",
                        "label": "Third-Party Models (20h)",
                        "usedPct": 28,
                        "remainingPct": 72,
                        "models": [
                            "vendor modelx 5.2",
                            "vendor-modelx-5.2",
                            "modelx-5.2",
                            "modelx-5.2-medium",
                        ],
                        "resetAt": now + 3600_000,
                    },
                ],
            },
        ]

        # Explicit CLI model IDs and explicit "auto" tag match their exact pool.
        for model, want_win in (
            ("gemini-pro-coordinator", "pro-next"),
            ("auto", "pro-next"),
            ("starlight-l-tf-high", "flash"),
            ("starlight-l-tf-medium", "flash"),
            ("modelx-5.2-medium", "third-party"),
        ):
            with self.subTest(model=model):
                res = run_node(
                    f"const r = Q.matchSessionPool({json.dumps(providers)}, {{app: 'cli', model: {json.dumps(model)}}}, {now});"
                    "return { keys: [...r.activeWindowKeys], highlightWin: r.highlight?.window?.id };"
                )
                self.assertEqual(res["keys"], [f"multi:{want_win}"])
                self.assertEqual(res["highlightWin"], want_win)

        # "auto" tag must be exact-token ONLY: unrelated models containing "auto" or unknown models never highlight.
        for model in ("auto-pilot", "autonomous-v1", "unknown-model-xyz"):
            with self.subTest(no_match_model=model):
                res = run_node(
                    f"const r = Q.matchSessionPool({json.dumps(providers)}, {{app: 'cli', model: {json.dumps(model)}}}, {now});"
                    "return { keys: [...r.activeWindowKeys], highlight: r.highlight };"
                )
                self.assertEqual(res["keys"], [])
                self.assertIsNone(res["highlight"])

        # When NO window explicitly lists "auto", sessionModel === "auto" still produces no highlight.
        no_auto_providers = json.loads(json.dumps(providers))
        no_auto_providers[0]["windows"][0]["models"] = [
            t for t in no_auto_providers[0]["windows"][0]["models"] if t != "auto"
        ]
        no_auto = run_node(
            f"const r = Q.matchSessionPool({json.dumps(no_auto_providers)}, {{app: 'cli', model: 'auto'}}, {now});"
            "return { keys: [...r.activeWindowKeys], highlight: r.highlight };"
        )
        self.assertEqual(no_auto["keys"], [])
        self.assertIsNone(no_auto["highlight"])

    def test_model_from_labels_reads_generic_and_prefixed_model_labels(self):
        got = run_node(
            "return ["
            "Q.modelFromLabels({ model: 'direct-1', 'alpha.model': 'other' }, 'alpha'),"
            "Q.modelFromLabels({ 'alpha.model': 'modelx-5.2-medium' }, 'alpha'),"
            "Q.modelFromLabels({ 'alpha.model': 'modelx-5.2-medium' }, 'cli'),"
            "Q.modelFromLabels({ 'alpha.model': 'auto' }, 'alpha'),"
            "Q.modelFromLabels({ 'alpha.model': '  ' }, 'alpha'),"
            "Q.modelFromLabels(null, 'alpha')"
            "];"
        )
        self.assertEqual(got, ["direct-1", "modelx-5.2-medium", "modelx-5.2-medium", None, None, None])

    def test_resolve_quota_target_follows_focused_remote_terminal_over_stale_local_agent(self):
        res = run_node(
            "const state = {"
            "  focused: { space: 'host-a/sp1', tab: 'host-a/tb1', pane: 'host-a/p1', terminal: 'host-a/t9' },"
            "  spaces: ["
            "    { id: 'sp-loc', active: false, machine: null, tabs: [{ id: 'tb-loc', active: true }] },"
            "    { id: 'host-a/sp1', active: true, machine: 'host-a', tabs: [{ id: 'host-a/tb1', active: true }] },"
            "  ],"
            "  panes: ["
            "    { pane: 'p-loc', tab: 'tb-loc', terminal: 't2', focused: false, app: 'runner' },"
            "    { pane: 'host-a/p1', tab: 'host-a/tb1', terminal: 'host-a/t9', focused: true, app: null, program: { key: 'program', name: 'cli', agent: false } },"
            "  ],"
            "  terminals: ["
            "    { address: 't2', state: 'live', program: { key: 'agent', name: 'runner', agent: true } },"
            "    { address: 'host-a/t9', state: 'live', program: { key: 'program', name: 'cli', agent: false } },"
            "  ],"
            "  agents: [{ address: 't2', app: 'runner' }],"
            "  lastAgent: 't2',"
            "  lastAny: 't2',"
            "  machineMode: 'follow',"
            "};"
            "return Q.resolveQuotaTarget(state);"
        )
        self.assertEqual(res["targetMachine"], "host-a")
        self.assertEqual(res["sessionAddr"], "host-a/t9")
        self.assertEqual(res["lastAny"], "host-a/t9")

        sibling = run_node(
            "return Q.resolveQuotaTarget({"
            "  focused: { space: 'host-a/sp1', tab: 'host-a/tb1', pane: 'host-a/p-sh', terminal: 'host-a/t-sh' },"
            "  spaces: [{ id: 'host-a/sp1', active: true, machine: 'host-a', tabs: [{ id: 'host-a/tb1', active: true }] }],"
            "  panes: ["
            "    { pane: 'host-a/p-ag', tab: 'host-a/tb1', terminal: 'host-a/t-ag', focused: false },"
            "    { pane: 'host-a/p-sh', tab: 'host-a/tb1', terminal: 'host-a/t-sh', focused: true },"
            "  ],"
            "  terminals: ["
            "    { address: 'host-a/t-ag', state: 'live' },"
            "    { address: 'host-a/t-sh', state: 'live' },"
            "  ],"
            "  agents: [{ address: 'host-a/t-ag' }],"
            "  lastAgent: null,"
            "  lastAny: null,"
            "  machineMode: 'follow',"
            "});"
        )
        self.assertEqual(sibling["targetMachine"], "host-a")
        self.assertEqual(sibling["sessionAddr"], "host-a/t-ag")


class MainJsWiring(unittest.TestCase):
    def test_mod_manifest_and_gpui_safety(self):
        manifest = json.loads(_read_text(MOD_JSON))
        self.assertEqual(manifest, {"place": "none", "title": "Quotas", "focusable": True})

        src = _read_text(MAIN_JS)
        self.assertRegex(src, r'import\s*\{[^}]*\bScrollHandle\b[^}]*\}\s*from\s*"gpui-base"')
        self.assertIn("ScrollHandle.new()", src)
        self.assertIn(".track_scroll(this.scroll)", src)
        self.assertIn("lsGet", src)
        self.assertIn("lsSet", src)
        self.assertIn("provider.quota(", src)
        self.assertIn("provider.session(", src)
        self.assertNotIn('shared("ob.inspect")', src)
        self.assertNotIn('"ob.inspect"', src)
        self.assertNotIn("overflow_x_scrollbar", src)
        self.assertIn('from "./quotas.js"', src)
        self.assertIn("matchSessionPool(", src)
        self.assertIn("formatWindow(", src)
        self.assertIn("mergeMachineQuotas(", src)

        render_src = src[src.index("  render(cx) {"):]
        non_resize = "\n".join(line for line in render_src.splitlines() if "on_size_change(" not in line)
        self.assertNotIn("cx.notify()", non_resize)

    def test_resolve_target_follows_active_tab_without_sticky_inspect(self):
        src = _read_text(MAIN_JS)
        qsrc = _read_text(QUOTAS_JS)
        self.assertNotIn('shared("ob.inspect")', src)
        self.assertIn("pinned: null", qsrc)
        body = src[src.index("  resolveTarget() {"):src.index("  shouldFetch(machine, now) {")]
        self.assertIn("resolveQuotaTarget(", body)
        self.assertIn("modelFromLabels(", body)
        self.assertIn("psess?.model", body)
        self.assertIn("provider.session(addr)", body)
        self.assertIn("tabAgent", qsrc)
        self.assertIn("isAgentAddr", qsrc)
        fetch_body = src[src.index("  fetch(machine, cx, force = false) {"):src.index("  setMachineMode(")]
        self.assertIn("this.seedGen !== gen", fetch_body)
        self.assertIn("finally {", fetch_body)
        should_body = src[src.index("  shouldFetch(machine, now) {"):src.index("  fetch(machine, cx, force = false) {")]
        self.assertIn("quotaFetchDue(", should_body)

    def test_ob_quotas_has_no_provider_names_or_python_runner(self):
        with open(Path(ROOT, "mods", "ob-feed", "providers", "index.json"), encoding="utf-8") as f:
            pids = json.load(f)
        tokens = set()
        for pid in pids:
            with open(Path(ROOT, "mods", "ob-feed", "providers", pid, "manifest.json"), encoding="utf-8") as f:
                m = json.load(f)
            for t in (m.get("id"), str(m.get("id", "")).capitalize(), m.get("name")):
                if t:
                    tokens.add(t)
        tok_re = re.compile("(?:" + "|".join(rf"(?<![A-Za-z]){re.escape(t)}(?![a-z])" for t in tokens) + ")")
        for p in (MAIN_JS, QUOTAS_JS):
            src = _read_text(p)
            self.assertIsNone(tok_re.search(src))
            self.assertNotRegex(src, r"\bpython3\b")
            self.assertNotIn("feed(", src)
            self.assertNotIn("ob.subagents", src)

    def test_state_and_locate_hooks_wired_in_main(self):
        src = _read_text(MAIN_JS)
        self.assertIn("locateCommand(c)", src)
        self.assertIn('verb === "state"', src)
        self.assertIn("ob-quotas: state", src)
        self.assertIn('mark(v_flex().id("q-active"), "q-active")', src)


if __name__ == "__main__":
    unittest.main()
