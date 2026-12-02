"""kit/machines.js under node: which machine a panel shows (mode, allowed list, the pick)."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import json
import os
import shutil
import subprocess
import unittest

MACHINES = os.path.join(home_guard.ROOT, "kit", "machines.js")
NODE = shutil.which("node")


def run_node(body):
    if not NODE:
        raise unittest.SkipTest("node is not installed")
    js = f"import * as M from {json.dumps('file://' + MACHINES)};\nconst out = (() => {{ {body} }})();\nconsole.log(JSON.stringify(out));\n"
    res = subprocess.run([NODE, "--input-type=module", "-e", js], capture_output=True, text=True, timeout=30)
    if res.returncode != 0:
        raise AssertionError(res.stderr.strip() or "node failed")
    return json.loads(res.stdout)


class Machines(unittest.TestCase):
    def test_mode_keeps_the_three_forms_and_falls_back_to_follow(self):
        got = run_node('return ["follow", "local", "remote:box-a", "remote:", "box-a", null, 7].map(M.normMachineMode);')
        self.assertEqual(got, ["follow", "local", "remote:box-a", "follow", "follow", "follow", "follow"])

    def test_configured_list_drops_blanks_and_repeats(self):
        got = run_node('return [M.normMachinesList([" box-a ", "", "box-a", null, "box-b"]), M.normMachinesList([]), M.normMachinesList("box-a")];')
        self.assertEqual(got, [["box-a", "box-b"], None, None])

    def test_allowed_is_the_configured_list_or_every_remote_then_local(self):
        got = run_node('return [M.allowedMachines(["box-a", "box-b"], ["box-b"]), M.allowedMachines(["box-a", null], null), M.allowedMachines(null, [])];')
        self.assertEqual(got, [["box-b"], ["box-a", "local"], ["local"]])

    def test_explicit_mode_wins_when_its_machine_is_allowed(self):
        got = run_node('''
            const all = ["box-a", "box-b", "local"];
            return {
              local: M.pickMachine({ mode: "local", allowed: all, focusedMachine: "box-a" }),
              remote: M.pickMachine({ mode: "remote:box-b", allowed: all, focusedMachine: "box-a" }),
              localNotAllowed: M.pickMachine({ mode: "local", allowed: ["box-a"], focusedMachine: null }),
              remoteNotAllowed: M.pickMachine({ mode: "remote:box-z", allowed: all, focusedMachine: "box-a" }),
              nothingAllowed: M.pickMachine({ mode: "follow", allowed: [] }),
            };''')
        self.assertEqual(got, {"local": None, "remote": "box-b", "localNotAllowed": "box-a", "remoteNotAllowed": "box-a",
                               "nothingAllowed": None})

    def test_follow_takes_the_focused_machine_then_the_space_then_the_first_allowed(self):
        got = run_node('''
            const all = ["box-a", "box-b", "local"];
            return {
              focused: M.pickMachine({ allowed: all, focusedMachine: "box-b", spaceMachine: "box-a" }),
              space: M.pickMachine({ allowed: ["box-a"], focusedMachine: "box-b", spaceMachine: "box-a" }),
              first: M.pickMachine({ allowed: ["box-a", "box-b"], focusedMachine: "box-c", spaceMachine: "box-d" }),
              nothingFocused: M.pickMachine({ allowed: all }),
              nothingFocusedLocalNotAllowed: M.pickMachine({ allowed: ["box-a", "box-b"] }),
              blankFocusedIsNotThisComputer: M.pickMachine({ allowed: all, focusedMachine: "", spaceMachine: "box-b" }),
            };''')
        self.assertEqual(got, {"focused": "box-b", "space": "box-a", "first": "box-a", "nothingFocused": None,
                               "nothingFocusedLocalNotAllowed": "box-a", "blankFocusedIsNotThisComputer": "box-b"})

    def test_prefer_remote_takes_the_first_remote_when_nothing_is_focused(self):
        got = run_node('''
            const all = ["box-a", "box-b", "local"];
            return {
              nothingFocused: M.pickMachine({ allowed: all, preferRemote: true }),
              focused: M.pickMachine({ allowed: all, focusedMachine: "box-b", preferRemote: true }),
              onlyLocal: M.pickMachine({ allowed: ["local"], preferRemote: true }),
              explicitLocal: M.pickMachine({ mode: "local", allowed: all, preferRemote: true }),
            };''')
        self.assertEqual(got, {"nothingFocused": "box-a", "focused": "box-b", "onlyLocal": None, "explicitLocal": None})


if __name__ == "__main__":
    unittest.main()
