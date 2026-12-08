"""mods/ob-feed: the scanner and the status-row segment. main.js needs the app, so the checks on it read the source
(weak: no app here); the pure parts run under node."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import os
import shutil
import unittest
from pathlib import Path
from node_stub import call_module

ROOT = home_guard.ROOT
MAIN = os.path.join(ROOT, "mods", "ob-feed", "main.js")
TICKER_AT = Path(ROOT, "mods", "ob-feed", "ticker_at.js")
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
        self.assertIn("scheduled", src[src.index("  scan(m, cx) {"):src.index("  publish(cx) {")])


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


if __name__ == "__main__":
    unittest.main()
