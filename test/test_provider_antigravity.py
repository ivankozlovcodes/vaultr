"""Tests for mods/ob-feed/providers/antigravity: boundary, identity, SQLite titles, and transcripts."""
import home_guard  # noqa: F401  (first: every test on a throwaway home)
import ast
import datetime
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(home_guard.ROOT)
PROVIDERS_DIR = ROOT / "mods" / "ob-feed" / "providers"
AGY_DIR = PROVIDERS_DIR / "antigravity"
PROVIDER_JS = ROOT / "kit" / "provider.js"
FIXTURE_TX = ROOT / "test" / "fixtures" / "providers" / "antigravity" / "transcript.jsonl"
CLAUDE_TX = ROOT / "test" / "fixtures" / "providers" / "claude" / "session.jsonl"
PI_TX = ROOT / "test" / "fixtures" / "providers" / "pi" / "session.jsonl"
NODE = shutil.which("node")

CID_1 = "11111111-2222-3333-4444-555555555555"
CID_2 = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def _read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _load_reader():
    ns = {}
    exec(compile(_read_text(AGY_DIR / "reader.py"), str(AGY_DIR / "reader.py"), "exec"), ns)
    return ns


def _assemble(mode):
    if not NODE:
        raise unittest.SkipTest("node is not installed: cannot run kit/provider.js")
    with open(PROVIDERS_DIR / "index.json", encoding="utf-8") as f:
        programs = json.load(f)
    payload = {"providersDir": str(PROVIDERS_DIR), "mode": mode, "programs": programs}
    js = (
        'import fs from "node:fs";\n'
        'import path from "node:path";\n'
        f'import * as P from {json.dumps(PROVIDER_JS.as_uri())};\n'
        'const cfg = JSON.parse(fs.readFileSync(0, "utf8"));\n'
        'const read = (p) => fs.readFileSync(p, "utf8");\n'
        'if (cfg.mode === "scan") {\n'
        '  const progs = cfg.programs\n'
        '    .filter((id) => fs.existsSync(path.join(cfg.providersDir, id, "scan.py")))\n'
        '    .map((id) => ({\n'
        '      id,\n'
        '      reader: fs.existsSync(path.join(cfg.providersDir, id, "reader.py")) ? read(path.join(cfg.providersDir, id, "reader.py")) : null,\n'
        '      scan: read(path.join(cfg.providersDir, id, "scan.py")),\n'
        '    }));\n'
        '  process.stdout.write(P.assembleScanner(read(path.join(cfg.providersDir, "scan_core.py")), progs));\n'
        '} else {\n'
        '  const readers = cfg.programs\n'
        '    .filter((id) => fs.existsSync(path.join(cfg.providersDir, id, "reader.py")))\n'
        '    .map((id) => ({\n'
        '      id,\n'
        '      reader: read(path.join(cfg.providersDir, id, "reader.py")),\n'
        '    }));\n'
        '  process.stdout.write(P.assembleReader(read(path.join(cfg.providersDir, "reader_main.py")), readers, cfg.mode));\n'
        '}\n'
    )
    res = subprocess.run([NODE, "--input-type=module", "-e", js], input=json.dumps(payload),
                         capture_output=True, text=True, timeout=30)
    if res.returncode != 0:
        raise AssertionError(res.stderr.strip() or "provider.js failed")
    return res.stdout


def _run_py(script_text, args, home, extra_env=None):
    env = dict(os.environ, HOME=str(home))
    if extra_env:
        env.update(extra_env)
    res = subprocess.run(
        [sys.executable, "-I", "-c", script_text, *[str(a) for a in args]],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )
    if res.returncode != 0:
        raise AssertionError(f"python3 exited {res.returncode}: {res.stderr.strip()[-400:]}")
    return json.loads(res.stdout.strip().splitlines()[-1])


def _make_summaries_db(db_path, rows):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "CREATE TABLE conversation_summaries "
            "(conversation_id TEXT PRIMARY KEY, title TEXT, last_modified_time TEXT)"
        )
        for cid, title, modified in rows:
            conn.execute(
                "INSERT INTO conversation_summaries (conversation_id, title, last_modified_time) VALUES (?, ?, ?)",
                (cid, title, modified),
            )
        conn.commit()
    finally:
        conn.close()


def _write_fake_proc(proc_root, pid, comm, argv, term, cwd, fd_targets=()):
    pdir = Path(proc_root, str(pid))
    (pdir / "fd").mkdir(parents=True)
    with open(pdir / "comm", "w", encoding="utf-8") as f:
        f.write(comm + "\n")
    with open(pdir / "cmdline", "wb") as f:
        f.write(b"\0".join(a.encode("utf-8") for a in argv) + b"\0")
    with open(pdir / "environ", "wb") as f:
        f.write(f"PATH=/usr/bin\0HC_TERMINAL_ID={term}\0".encode("utf-8"))
    os.symlink(cwd, pdir / "cwd")
    for idx, target in enumerate(fd_targets, start=3):
        os.symlink(target, pdir / "fd" / str(idx))


class AntigravityBoundaries(unittest.TestCase):
    def test_reads_only_dot_gemini_antigravity_cli_with_no_overrides_or_labels(self):
        manifest = json.loads(_read_text(AGY_DIR / "manifest.json"))
        self.assertEqual(manifest, {
            "id": "antigravity",
            "name": "Antigravity",
            "noun": "Antigravity agent",
            "caps": ["title", "transcript", "quota"],
        })

        allowed_dots = {".gemini", ".system_generated"}
        slash_dot = re.compile(r"/(\.[A-Za-z0-9_-]+)")
        quoted_dot = re.compile(r"""(["'])(\.[A-Za-z0-9_-]+)\1""")
        str_dot = re.compile(r"(?:^|/)(\.[A-Za-z0-9_-]+)")
        for p in sorted(AGY_DIR.iterdir()):
            if not p.is_file() or p.name == "quota.py":
                continue
            src = _read_text(p)
            with self.subTest(file=p.name):
                found = set(slash_dot.findall(src))
                found.update(m[1] for m in quoted_dot.findall(src))
                if p.suffix == ".py":
                    for node in ast.walk(ast.parse(src)):
                        if isinstance(node, ast.Constant) and isinstance(node.value, str):
                            found.update(str_dot.findall(node.value))
                file_allowed = allowed_dots | ({".config"} if p.name == "scan.py" else set())
                self.assertTrue(found.issubset(file_allowed), f"unexpected dot-folder token(s) in {p.name}: {sorted(found)}")
                if p.name != "scan.py":
                    self.assertNotIn("os.environ", src)
                    self.assertNotIn("getenv", src)
                self.assertNotIn("label", src.lower())
                if p.name != "scan.py":
                    self.assertNotIn("conversations", src)
        scan_src = _read_text(AGY_DIR / "scan.py")
        self.assertIn('os.path.join(HOME, ".gemini", "antigravity-cli")', scan_src)
        self.assertNotIn("OPT.get", scan_src.replace('OPT.get("fds")', ""))
        if "conversations" in scan_src:
            self.assertIn("?mode=ro", scan_src)


class AntigravityIdentityAndTitles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="agy-scan-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.agy = self.home / ".gemini" / "antigravity-cli"
        (self.agy / "presence").mkdir(parents=True)
        self.scanner = _assemble("scan")

    def test_agy_and_antigravity_without_presence_lock_yield_zero_rows(self):
        other_lock = self.root / "elsewhere" / "presence" / f"{CID_1}.lock"
        other_lock.parent.mkdir(parents=True)
        with open(other_lock, "wb"):
            pass
        bad_name = self.agy / "presence" / "not-a-uuid.lock"
        with open(bad_name, "wb"):
            pass

        # 1) procs fixture without fds or with lock outside ~/.gemini/antigravity-cli/presence/
        res_procs = _run_py(self.scanner, [json.dumps({
            "procs": [
                {"pid": 900001, "term": "tagy1", "comm": "agy", "cwd": "/srv/work"},
                {"pid": 900002, "term": "tagy2", "comm": "antigravity", "cwd": "/srv/work", "fds": [str(other_lock)]},
                {"pid": 900003, "term": "tagy3", "comm": "agy", "cwd": "/srv/work", "fds": [str(bad_name)]},
            ],
        })], self.home)
        self.assertEqual(res_procs["terms"], {})

        # 2) Linux procRoot without presence lock
        proc_dir = self.root / "proc"
        _write_fake_proc(proc_dir, 900004, "agy", ["agy"], "tagy4", "/srv/work", fd_targets=[str(other_lock)])
        _write_fake_proc(proc_dir, 900005, "antigravity", ["antigravity"], "tagy5", "/srv/work", fd_targets=[])
        res_proc = _run_py(self.scanner, [json.dumps({"procRoot": str(proc_dir)})], self.home)
        self.assertEqual(res_proc["terms"], {})

        # 3) macOS psOutput without matching presence lock in lsof
        ps_out = {
            "list": "\n".join([
                "  900006 Sat Nov 14 10:41:08 2026 agy             agy",
                "  900007 Sat Nov 14 10:41:08 2026 antigravity     /usr/local/bin/antigravity",
                "",
            ]),
            "env": "\n".join([
                "900006 agy HC_TERMINAL_ID=tagy6",
                "900007 antigravity HC_TERMINAL_ID=tagy7",
            ]),
            "cwd": "p900006\nfcwd\nn/srv/work\np900007\nfcwd\nn/srv/work\n",
            "lsof": f"p900006\nf3\nn{other_lock}\np900007\nf3\nn{bad_name}\n",
        }
        res_ps = _run_py(self.scanner, [json.dumps({"psOutput": ps_out})], self.home)
        self.assertEqual(res_ps["terms"], {})

    def test_sqlite_title_updated_at_and_transcript_via_proc_lsof_and_open_fd(self):
        modified_iso = "2026-11-18 12:34:56.250000000 +00:00"
        expected_ms = int(datetime.datetime(2026, 11, 18, 12, 34, 56, 250000, tzinfo=datetime.timezone.utc).timestamp() * 1000)
        _make_summaries_db(self.agy / "conversation_summaries.db", [
            (CID_1, "Investigate port mismatch", modified_iso),
            (CID_2, "macOS session title", "2026-11-18T13:00:00Z"),
        ])
        tx1 = self.agy / "brain" / CID_1 / ".system_generated" / "logs" / "transcript.jsonl"
        tx1.parent.mkdir(parents=True)
        shutil.copyfile(FIXTURE_TX, tx1)
        lock1 = self.agy / "presence" / f"{CID_1}.lock"
        lock2 = self.agy / "presence" / f"{CID_2}.lock"
        with open(lock1, "wb"), open(lock2, "wb"):
            pass

        # A) Real open lock fd held by current process (works on Linux /proc/<pid>/fd and macOS lsof)
        with open(lock1, "rb"):
            res_live = _run_py(self.scanner, [json.dumps({
                "procs": [{"pid": os.getpid(), "term": "tagy_live", "comm": "agy", "cwd": "/srv/work"}],
            })], self.home)
        self.assertEqual(res_live["errors"], [])
        row_live = res_live["terms"]["tagy_live"]
        self.assertEqual(row_live["provider"], "antigravity")
        self.assertEqual(row_live["name"], "Investigate port mismatch")
        self.assertEqual(row_live["session"], CID_1)
        self.assertEqual(row_live["transcript"], str(tx1))
        self.assertEqual(row_live["updatedAt"], expected_ms)

        # B) Linux procRoot symlink fd
        proc_dir = self.root / "proc"
        _write_fake_proc(proc_dir, 910001, "antigravity", ["antigravity"], "tagy_linux", "/srv/linux", fd_targets=[str(lock1)])
        res_linux = _run_py(self.scanner, [json.dumps({"procRoot": str(proc_dir)})], self.home)
        row_linux = res_linux["terms"]["tagy_linux"]
        self.assertEqual(row_linux["provider"], "antigravity")
        self.assertEqual(row_linux["name"], "Investigate port mismatch")
        self.assertEqual(row_linux["session"], CID_1)
        self.assertEqual(row_linux["transcript"], str(tx1))
        self.assertEqual(row_linux["updatedAt"], expected_ms)

        # C) macOS psOutput + lsof (CID_2 has no transcript.jsonl yet -> transcript is None)
        expected_ms_2 = int(datetime.datetime(2026, 11, 18, 13, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
        ps_out = {
            "list": "  920001 Sat Nov 14 10:41:08 2026 agy             /usr/local/bin/agy\n",
            "env": "920001 agy HC_TERMINAL_ID=tagy_mac\n",
            "cwd": "p920001\nfcwd\nn/srv/mac\n",
            "lsof": f"p920001\nf0\nn/dev/ttys001\nf4\nn{lock2}\n",
        }
        res_mac = _run_py(self.scanner, [json.dumps({"psOutput": ps_out})], self.home)
        row_mac = res_mac["terms"]["tagy_mac"]
        self.assertEqual(row_mac["provider"], "antigravity")
        self.assertEqual(row_mac["name"], "macOS session title")
        self.assertEqual(row_mac["session"], CID_2)
        self.assertIsNone(row_mac["transcript"])
        self.assertEqual(row_mac["updatedAt"], expected_ms_2)

        # D) Node-wrapped agy command with open lock confirms; unrelated node binary does not
        res_node = _run_py(self.scanner, [json.dumps({
            "procs": [
                {"pid": 930001, "term": "tnode_agy", "comm": "node", "cwd": "/srv/work", "args": ["node", "/usr/local/bin/agy"], "fds": [str(lock1)]},
                {"pid": 930002, "term": "tnode_other", "comm": "node", "cwd": "/srv/work", "args": ["node", "/usr/local/bin/other"], "fds": [str(lock1)]},
            ],
        })], self.home)
        self.assertEqual(sorted(res_node["terms"].keys()), ["tnode_agy"])

    def test_missing_or_corrupt_summaries_db_falls_back_cleanly(self):
        tx1 = self.agy / "brain" / CID_1 / ".system_generated" / "logs" / "transcript.jsonl"
        tx1.parent.mkdir(parents=True)
        shutil.copyfile(FIXTURE_TX, tx1)
        os.utime(tx1, (1700000123, 1700000123))
        lock1 = self.agy / "presence" / f"{CID_1}.lock"
        with open(lock1, "wb"):
            pass

        # No DB yet -> name=None, updatedAt=transcript mtime ms
        res_no_db = _run_py(self.scanner, [json.dumps({
            "procs": [{"pid": 940001, "term": "t_nodb", "comm": "agy", "cwd": "/srv/work", "fds": [str(lock1)]}],
        })], self.home)
        self.assertEqual(res_no_db["errors"], [])
        row = res_no_db["terms"]["t_nodb"]
        self.assertIsNone(row["name"])
        self.assertEqual(row["transcript"], str(tx1))
        self.assertEqual(row["updatedAt"], 1700000123000)

        # Corrupt DB -> still no crash or scanner error
        with open(self.agy / "conversation_summaries.db", "wb") as f:
            f.write(b"not a sqlite database")
        res_bad_db = _run_py(self.scanner, [json.dumps({
            "procs": [{"pid": 940002, "term": "t_baddb", "comm": "agy", "cwd": "/srv/work", "fds": [str(lock1)]}],
        })], self.home)
        self.assertEqual(res_bad_db["errors"], [])
        self.assertIsNone(res_bad_db["terms"]["t_baddb"]["name"])
        self.assertEqual(res_bad_db["terms"]["t_baddb"]["updatedAt"], 1700000123000)

    def test_config_overrides_and_transcript_model_extraction(self):
        app_home = self.root / "app"
        app_home.mkdir(parents=True)
        custom_dir = self.home / ".gemini" / "custom-agy"
        (custom_dir / "presence").mkdir(parents=True)
        (app_home / "antigravity.json").write_text(json.dumps({
            "dir": str(custom_dir),
            "bin": "/opt/custom/bin/runner-cli",
            "apps": ["custom-agent"],
            "bins": ["runner-cli", "custom-agent"],
        }), encoding="utf-8")
        _make_summaries_db(custom_dir / "conversation_summaries.db", [
            (CID_1, "Custom config session", "2026-11-18T14:00:00Z"),
        ])
        tx1 = custom_dir / "brain" / CID_1 / ".system_generated" / "logs" / "transcript.jsonl"
        tx1.parent.mkdir(parents=True)
        tx1.write_text("\n".join([
            json.dumps({"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "hi"}),
            json.dumps({"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "model": "gemini-old", "content": "a"}),
            json.dumps({"step_index": 2, "source": "MODEL", "type": "PLANNER_RESPONSE", "model": "modelx-5.2-medium", "content": "b"}),
            json.dumps({"step_index": 3, "source": "MODEL", "type": "GENERIC", "content": "tool out"}),
        ]) + "\n", encoding="utf-8")
        lock1 = custom_dir / "presence" / f"{CID_1}.lock"
        with open(lock1, "wb"):
            pass

        extra_env = {"HERDR_APP_HOME": str(app_home)}
        proc_dir = self.root / "proc_cfg"
        _write_fake_proc(proc_dir, 950001, "runner-cli", ["/opt/custom/bin/runner-cli"], "t_cfg_ok", "/srv/work", fd_targets=[str(lock1)])
        _write_fake_proc(proc_dir, 950002, "runner-cli", ["/opt/custom/bin/runner-cli"], "t_cfg_nolock", "/srv/work", fd_targets=[])
        res_linux = _run_py(self.scanner, [json.dumps({"procRoot": str(proc_dir)})], self.home, extra_env=extra_env)
        self.assertEqual(res_linux["errors"], [])
        self.assertEqual(sorted(res_linux["terms"].keys()), ["t_cfg_ok"])
        row = res_linux["terms"]["t_cfg_ok"]
        self.assertEqual(row["provider"], "antigravity")
        self.assertEqual(row["name"], "Custom config session")
        self.assertEqual(row["model"], "modelx-5.2-medium")
        self.assertEqual(row["transcript"], str(tx1))

        ps_out = {
            "list": "  950003 Sat Nov 14 10:41:08 2026 inner-bin       /var/tmp/inner-bin --app_data_dir=custom-agy\n",
            "env": "950003 inner-bin HC_TERMINAL_ID=t_cfg_mac\n",
            "cwd": "p950003\nfcwd\nn/srv/mac\n",
            "lsof": f"p950003\nf4\nn{lock1}\n",
        }
        res_mac = _run_py(self.scanner, [json.dumps({"psOutput": ps_out})], self.home, extra_env=extra_env)
        self.assertEqual(res_mac["errors"], [])
        self.assertEqual(sorted(res_mac["terms"].keys()), ["t_cfg_mac"])
        self.assertEqual(res_mac["terms"]["t_cfg_mac"]["model"], "modelx-5.2-medium")


def _pb_varint(val):
    out = bytearray()
    v = int(val)
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def _pb_bytes(field_num, data):
    raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    return _pb_varint((field_num << 3) | 2) + _pb_varint(len(raw)) + raw


def _pb_int(field_num, val):
    return _pb_varint((field_num << 3) | 0) + _pb_varint(val)


def _make_step_blobs(cid, idx, tool_name, args_obj, task_desc=None, short_desc=None, step_status=2):
    tool_call = _pb_bytes(1, f"call_{idx}") + _pb_bytes(2, tool_name) + _pb_bytes(3, json.dumps(args_obj))
    metadata = _pb_bytes(4, tool_call)
    step_payload = _pb_int(1, 132) + _pb_int(4, step_status) + _pb_bytes(5, metadata)
    task_details = None
    if task_desc is not None:
        task_details = _pb_bytes(1, f"{cid}/task-{idx}") + _pb_bytes(4, task_desc)
        if short_desc is not None:
            task_details += _pb_bytes(7, short_desc)
    return metadata, task_details, step_payload


def _make_conv_db(db_path, rows, wal=False):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    try:
        if wal:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA wal_autocheckpoint=0")
        conn.execute(
            "CREATE TABLE steps ("
            "idx INTEGER PRIMARY KEY, step_type INTEGER NOT NULL DEFAULT 0, "
            "status INTEGER NOT NULL DEFAULT 0, metadata BLOB, task_details BLOB, step_payload BLOB)"
        )
        for idx, stype, status, meta, td, sp in rows:
            conn.execute(
                "INSERT INTO steps (idx, step_type, status, metadata, task_details, step_payload) VALUES (?, ?, ?, ?, ?, ?)",
                (idx, stype, status, meta, td, sp),
            )
        conn.commit()
    finally:
        conn.close()


class AntigravityScheduledTasks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="agy-sched-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.agy = self.home / ".gemini" / "antigravity-cli"
        (self.agy / "presence").mkdir(parents=True)
        self.scanner = _assemble("scan")

    def _scan_one(self, cid, term="t_sched"):
        lock = self.agy / "presence" / f"{cid}.lock"
        lock.write_bytes(b"")
        return _run_py(self.scanner, [json.dumps({
            "procs": [{"pid": 960001, "term": term, "comm": "agy", "cwd": "/srv/work", "fds": [str(lock)]}],
        })], self.home)

    def test_detects_active_cron_and_timer_and_counts_multiple(self):
        m1, td1, sp1 = _make_step_blobs(
            CID_1, 10, "schedule",
            {"CronExpression": "*/5 * * * *", "Prompt": "check status"},
            task_desc="Cron: */5 * * * *, Prompt: check status",
            short_desc="cron (every 5 minutes)",
            step_status=2,
        )
        m2, td2, sp2 = _make_step_blobs(
            CID_1, 11, "schedule",
            {"DurationSeconds": 3600, "Prompt": "wake up"},
            task_desc="Timer: 1h, Prompt: wake up",
            short_desc="1h timer",
            step_status=2,
        )
        _make_conv_db(self.agy / "conversations" / f"{CID_1}.db", [
            (10, 132, 2, m1, td1, sp1),
        ])
        res_cron = self._scan_one(CID_1, "t_cron")
        self.assertEqual(res_cron["errors"], [])
        self.assertEqual(res_cron["terms"]["t_cron"].get("scheduled"), 1)

        _make_conv_db(self.agy / "conversations" / f"{CID_2}.db", [
            (10, 132, 2, m1, td1, sp1),
            (11, 132, 2, m2, td2, sp2),
        ])
        res_both = self._scan_one(CID_2, "t_both")
        self.assertEqual(res_both["errors"], [])
        self.assertEqual(res_both["terms"]["t_both"].get("scheduled"), 2)

    def test_ignores_finished_killed_and_non_schedule_running_steps(self):
        m_done, td_done, sp_done = _make_step_blobs(
            CID_1, 1, "schedule", {"DurationSeconds": 60, "Prompt": "done"},
            task_desc="Timer: 1m, Prompt: done", step_status=3,
        )
        m_err, td_err, sp_err = _make_step_blobs(
            CID_1, 2, "schedule", {"CronExpression": "0 * * * *", "Prompt": "killed"},
            task_desc="Cron: 0 * * * *, Prompt: killed", step_status=7,
        )
        m_read, td_read, sp_read = _make_step_blobs(
            CID_1, 3, "read_file",
            {"Path": "/srv/fake-cron.txt"},
            task_desc="Cron: fake output mentioning schedule and Timer: 1h",
            step_status=2,
        )
        m_fg, td_fg, sp_fg = _make_step_blobs(
            CID_1, 4, "run_command",
            {"CommandLine": "echo foreground"},
            task_desc=None,
            step_status=2,
        )
        m_bg_done, td_bg_done, sp_bg_done = _make_step_blobs(
            CID_1, 5, "run_command",
            {"CommandLine": "wait-cmd --watch"},
            task_desc="wait-cmd --watch",
            step_status=3,
        )
        m_bg_cancel, td_bg_cancel, sp_bg_cancel = _make_step_blobs(
            CID_1, 6, "run_command",
            {"CommandLine": "wait-cmd --watch"},
            task_desc="wait-cmd --watch",
            step_status=6,
        )
        _make_conv_db(self.agy / "conversations" / f"{CID_1}.db", [
            (1, 132, 3, m_done, td_done, sp_done),
            (2, 132, 7, m_err, td_err, sp_err),
            (3, 132, 2, m_read, td_read, sp_read),
            (4, 132, 2, m_fg, td_fg, sp_fg),
            (5, 132, 3, m_bg_done, td_bg_done, sp_bg_done),
            (6, 132, 6, m_bg_cancel, td_bg_cancel, sp_bg_cancel),
        ])
        res = self._scan_one(CID_1, "t_idle")
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["terms"]["t_idle"].get("scheduled", 0), 0)

    def test_detects_active_background_run_command_and_workflow_tasks(self):
        m_bg, td_bg, sp_bg = _make_step_blobs(
            CID_1, 1, "run_command",
            {"CommandLine": "wait-cmd --watch"},
            task_desc="wait-cmd --watch",
            short_desc="Wait for remote event",
            step_status=2,
        )
        _make_conv_db(self.agy / "conversations" / f"{CID_1}.db", [
            (1, 132, 2, m_bg, td_bg, sp_bg),
        ])
        res_one = self._scan_one(CID_1, "t_bg")
        self.assertEqual(res_one["errors"], [])
        self.assertEqual(res_one["terms"]["t_bg"].get("scheduled"), 1)

        m_sched, td_sched, sp_sched = _make_step_blobs(
            CID_2, 2, "schedule",
            {"CronExpression": "*/5 * * * *", "Prompt": "poll"},
            task_desc="Cron: */5 * * * *, Prompt: poll",
            step_status=2,
        )
        m_wf, td_wf, sp_wf = _make_step_blobs(
            CID_2, 3, "run_workflow",
            {"Description": "Fan out review"},
            task_desc="Fan out review workflow",
            step_status=2,
        )
        m_fg, td_fg, sp_fg = _make_step_blobs(
            CID_2, 4, "run_command",
            {"CommandLine": "ls"},
            task_desc=None,
            step_status=2,
        )
        m_done, td_done, sp_done = _make_step_blobs(
            CID_2, 5, "run_command",
            {"CommandLine": "wait-cmd --watch"},
            task_desc="wait-cmd --watch",
            step_status=3,
        )
        _make_conv_db(self.agy / "conversations" / f"{CID_2}.db", [
            (1, 132, 2, m_bg, td_bg, sp_bg),
            (2, 132, 2, m_sched, td_sched, sp_sched),
            (3, 132, 2, m_wf, td_wf, sp_wf),
            (4, 132, 2, m_fg, td_fg, sp_fg),
            (5, 132, 3, m_done, td_done, sp_done),
        ])
        res_mix = self._scan_one(CID_2, "t_mix")
        self.assertEqual(res_mix["errors"], [])
        self.assertEqual(res_mix["terms"]["t_mix"].get("scheduled"), 3)

        cid_wal = "22222222-3333-4444-5555-666666666666"
        _make_conv_db(
            self.agy / "conversations" / f"{cid_wal}.db",
            [(1, 132, 2, m_bg, td_bg, sp_bg)],
            wal=True,
        )
        res_wal = self._scan_one(cid_wal, "t_wal_bg")
        self.assertEqual(res_wal["errors"], [])
        self.assertEqual(res_wal["terms"]["t_wal_bg"].get("scheduled"), 1)

        cid_json = "33333333-4444-5555-6666-777777777777"
        sp_json = json.dumps({"tool": "run_command"}).encode("utf-8")
        _make_conv_db(
            self.agy / "conversations" / f"{cid_json}.db",
            [
                (1, 132, 2, None, td_bg, sp_json),
                (2, 132, 2, None, None, sp_json),
            ],
        )
        res_json = self._scan_one(cid_json, "t_json_bg")
        self.assertEqual(res_json["errors"], [])
        self.assertEqual(res_json["terms"]["t_json_bg"].get("scheduled"), 1)

    def test_missing_corrupt_and_wal_conversation_db(self):
        # Missing DB: no error, no file created
        db_missing = self.agy / "conversations" / f"{CID_1}.db"
        res_missing = self._scan_one(CID_1, "t_miss")
        self.assertEqual(res_missing["errors"], [])
        self.assertEqual(res_missing["terms"]["t_miss"].get("scheduled", 0), 0)
        self.assertFalse(db_missing.exists())

        # Corrupt DB: no error, scheduled == 0
        db_missing.parent.mkdir(parents=True, exist_ok=True)
        db_missing.write_bytes(b"corrupt sqlite bytes")
        res_corrupt = self._scan_one(CID_1, "t_bad")
        self.assertEqual(res_corrupt["errors"], [])
        self.assertEqual(res_corrupt["terms"]["t_bad"].get("scheduled", 0), 0)

        # WAL DB with active timer committed into WAL (uncheckpointed)
        m_wal, td_wal, sp_wal = _make_step_blobs(
            CID_2, 5, "schedule", {"DurationSeconds": 180, "Prompt": "wal timer"},
            task_desc="Timer: 3m, Prompt: wal timer", short_desc="3m timer", step_status=2,
        )
        wal_db = self.agy / "conversations" / f"{CID_2}.db"
        _make_conv_db(wal_db, [(5, 132, 2, m_wal, td_wal, sp_wal)], wal=True)
        res_wal = self._scan_one(CID_2, "t_wal")
        self.assertEqual(res_wal["errors"], [])
        self.assertEqual(res_wal["terms"]["t_wal"].get("scheduled"), 1)


class AntigravityReaderUnitTests(unittest.TestCase):
    def test_results_attach_in_call_order_and_generic_never_becomes_assistant(self):
        ns = _load_reader()
        records = [
            {
                "step_index": 0,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-11-18T10:00:00Z",
                "thinking": "Run three steps.",
                "content": "",
                "tool_calls": [
                    {"name": "read_file", "args": {"Path": "/srv/a.txt"}},
                    {"name": "run_command", "args": {"CommandLine": "check-b"}},
                    {"name": "write_file", "args": {"Path": "/srv/c.txt"}},
                ],
            },
            {
                "step_index": 1,
                "source": "MODEL",
                "type": "GENERIC",
                "created_at": "2026-11-18T10:00:01Z",
                "content": "contents of a",
            },
            {
                "step_index": 2,
                "source": "MODEL",
                "type": "GENERIC",
                "created_at": "2026-11-18T10:00:02Z",
                "content": "check-b failed",
                "error": "exit status 2",
            },
            {
                "step_index": 3,
                "source": "MODEL",
                "type": "GENERIC",
                "created_at": "2026-11-18T10:00:03Z",
                "content": "wrote /srv/c.txt",
            },
            {
                "step_index": 4,
                "source": "MODEL",
                "type": "GENERIC",
                "created_at": "2026-11-18T10:00:04Z",
                "content": "trailing model note with nothing pending " + ("x" * 220),
            },
        ]
        evs = ns["events"](records)
        self.assertEqual([e["k"] for e in evs], ["tool", "tool", "tool", "meta"])
        self.assertNotIn("assistant", [e["k"] for e in evs])
        self.assertEqual(evs[0]["tool"], "read_file")
        self.assertEqual(evs[0]["args"], "/srv/a.txt")
        self.assertEqual(evs[0]["result"], "contents of a")
        self.assertFalse(evs[0]["error"])
        self.assertEqual(evs[1]["tool"], "run_command")
        self.assertEqual(evs[1]["args"], "check-b")
        self.assertEqual(evs[1]["result"], "check-b failed")
        self.assertTrue(evs[1]["error"])
        self.assertEqual(evs[2]["tool"], "write_file")
        self.assertEqual(evs[2]["args"], "/srv/c.txt")
        self.assertEqual(evs[2]["result"], "wrote /srv/c.txt")
        self.assertFalse(evs[2]["error"])
        self.assertLessEqual(len(evs[3]["text"]), 200)

    def test_call_without_result_stays_open_at_eof_and_after_new_turn_or_planner(self):
        ns = _load_reader()
        records = [
            {
                "step_index": 0,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-11-18T10:00:00Z",
                "content": "",
                "tool_calls": [
                    {"name": "read_file", "args": {"Path": "/srv/first.txt"}},
                    {"name": "read_file", "args": {"Path": "/srv/unanswered_before_user.txt"}},
                ],
            },
            {
                "step_index": 1,
                "source": "MODEL",
                "type": "GENERIC",
                "created_at": "2026-11-18T10:00:01Z",
                "content": "first result",
            },
            {
                "step_index": 2,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "created_at": "2026-11-18T10:00:02Z",
                "content": "Interrupt and switch target.",
            },
            {
                "step_index": 3,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-11-18T10:00:03Z",
                "content": "",
                "tool_calls": [{"name": "edit_file", "args": {"Path": "/srv/unanswered_before_planner.txt"}}],
            },
            {
                "step_index": 4,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-11-18T10:00:04Z",
                "content": "",
                "tool_calls": [
                    {"name": "run_command", "args": {"CommandLine": "make check"}},
                    {"name": "run_command", "args": {"CommandLine": "make lint"}},
                ],
            },
            {
                "step_index": 5,
                "source": "MODEL",
                "type": "GENERIC",
                "created_at": "2026-11-18T10:00:05Z",
                "content": "make check ok",
            },
        ]
        evs = ns["events"](records)
        tools = [e for e in evs if e["k"] == "tool"]
        self.assertEqual(len(tools), 5)
        self.assertEqual(tools[0]["result"], "first result")
        self.assertNotIn("result", tools[1])
        self.assertNotIn("result", tools[2])
        self.assertEqual(tools[3]["args"], "make check")
        self.assertEqual(tools[3]["result"], "make check ok")
        self.assertNotIn("result", tools[4])

    def test_system_message_clipping_error_message_checkpoint_and_id_fallback(self):
        ns = _load_reader()
        records = [
            {
                "step_index": 0,
                "source": "SYSTEM",
                "type": "SYSTEM_MESSAGE",
                "created_at": "2026-11-18T10:00:00Z",
                "content": "notice: " + ("z" * 240),
            },
            {
                "step_index": 1,
                "source": "SYSTEM",
                "type": "ERROR_MESSAGE",
                "created_at": "2026-11-18T10:00:01Z",
                "error": "upstream deadline exceeded",
            },
            {
                "step_index": 2,
                "source": "SYSTEM",
                "type": "CHECKPOINT",
                "created_at": "2026-11-18T10:00:02Z",
                "content": "checkpoint marker",
            },
            {
                "step_index": 3,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-11-18T10:00:03Z",
                "content": "",
                "tool_calls": [
                    {"id": "c1", "name": "read_file", "args": {"Path": "/srv/one"}},
                    {"id": "c2", "name": "read_file", "args": {"Path": "/srv/two"}},
                ],
            },
            {
                "step_index": 4,
                "source": "MODEL",
                "type": "GENERIC",
                "created_at": "2026-11-18T10:00:04Z",
                "tool_call_id": "c2",
                "content": "result two",
            },
            {
                "step_index": 5,
                "source": "MODEL",
                "type": "GENERIC",
                "created_at": "2026-11-18T10:00:05Z",
                "tool_call_id": "c1",
                "content": "result one",
            },
        ]
        evs = ns["events"](records)
        self.assertEqual([e["k"] for e in evs], ["meta", "meta", "tool", "tool"])
        self.assertEqual(len(evs[0]["text"]), 200)
        self.assertNotIn("error", evs[0])
        self.assertEqual(evs[1]["text"], "upstream deadline exceeded")
        self.assertTrue(evs[1].get("error"))
        self.assertEqual(evs[2]["result"], "result one")
        self.assertEqual(evs[3]["result"], "result two")


@unittest.skipUnless(NODE, "node is not installed: cannot test kit/provider.js")
class AntigravityTranscriptAndFacade(unittest.TestCase):
    def test_provider_transcript_and_caps_over_twelve_record_synthetic_transcript(self):
        with tempfile.TemporaryDirectory(prefix="agy-tx-") as tmp:
            tx_path = Path(tmp) / "transcript.jsonl"
            shutil.copyfile(FIXTURE_TX, tx_path)
            with open(tx_path, encoding="utf-8") as f:
                raw_lines = [ln for ln in f if ln.strip()]
            self.assertEqual(len(raw_lines), 12)
            raw_records = [json.loads(ln) for ln in raw_lines]

            ns = _load_reader()
            direct_evs = ns["events"](raw_records)
            self.assertEqual(
                [e["k"] for e in direct_evs],
                ["user", "assistant", "tool", "tool", "meta", "tool", "meta", "tool", "assistant"],
            )
            self.assertNotIn("error", direct_evs[4])
            self.assertTrue(direct_evs[6].get("error"))
            self.assertEqual(direct_evs[6]["text"], "Transient telemetry upload timeout")

            with open(AGY_DIR / "manifest.json", encoding="utf-8") as f:
                manifest = json.load(f)

            js = (
                'import fs from "node:fs";\n'
                'import { execFileSync } from "node:child_process";\n'
                f'import {{ makeProvider }} from {json.dumps(PROVIDER_JS.as_uri())};\n'
                'const readTextFile = async (p) => fs.readFileSync(p, "utf8");\n'
                'const exec = async (cmd, args) => {\n'
                '  const stdout = execFileSync(cmd, args, { encoding: "utf8" });\n'
                '  return { code: 0, stdout, stderr: "" };\n'
                '};\n'
                'const feed = {\n'
                '  v: 2,\n'
                f'  providers: {{ antigravity: {json.dumps(manifest)} }},\n'
                '  terms: {\n'
                f'    tagy1: {{ provider: "antigravity", name: "Port check", session: {json.dumps(CID_1)}, transcript: {json.dumps(str(tx_path))}, updatedAt: 1700000000000 }},\n'
                '  },\n'
                '};\n'
                'const p = makeProvider({ feed: () => feed, exec, readTextFile, appHome: () => ' + json.dumps(str(ROOT)) + ' });\n'
                'const sess = p.session("tagy1");\n'
                'const cap = p.of("antigravity");\n'
                'const tx = await p.transcript("tagy1");\n'
                'const usg = await p.usage("tagy1");\n'
                'const qt = await p.quota();\n'
                'console.log(JSON.stringify({\n'
                '  title: sess.title,\n'
                '  prompts: sess.prompts,\n'
                '  caps: cap.caps,\n'
                '  canTitle: cap.can("title"),\n'
                '  canTx: cap.can("transcript"),\n'
                '  canQuota: cap.can("quota"),\n'
                '  canUsage: cap.can("usage"),\n'
                '  tx,\n'
                '  usg,\n'
                '  qt,\n'
                '}));\n'
            )
            res = subprocess.run([NODE, "--input-type=module", "-e", js], capture_output=True, text=True, timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            got = json.loads(res.stdout)

            self.assertEqual(got["title"], "Port check")
            self.assertEqual(got["prompts"], [])
            self.assertEqual(got["caps"], ["title", "transcript", "quota"])
            self.assertTrue(got["canTitle"])
            self.assertTrue(got["canTx"])
            self.assertTrue(got["canQuota"])
            self.assertFalse(got["canUsage"])
            self.assertEqual(got["usg"]["reason"], "unsupported")
            self.assertTrue(got["qt"]["ok"])
            self.assertEqual(got["qt"]["providers"], [])

            tx = got["tx"]
            self.assertTrue(tx["ok"])
            self.assertEqual(tx["format"], "antigravity")
            entries = tx["entries"]
            self.assertEqual(
                [e["k"] for e in entries],
                ["user", "assistant", "tool", "tool", "meta", "tool", "meta", "tool", "assistant"],
            )
            self.assertEqual(entries[0]["text"], "Check service config and verify port 8443.")
            self.assertNotIn("Inspect config.json and run the port suite.", json.dumps(entries))
            self.assertNotIn("checkpoint 8", json.dumps(entries))
            self.assertEqual(entries[2]["tool"], "read_file")
            self.assertEqual(entries[2]["args"], "/srv/app/config.json")
            self.assertEqual(entries[2]["result"], '{"port":8080}')
            self.assertFalse(entries[2]["error"])
            self.assertEqual(entries[3]["tool"], "run_command")
            self.assertEqual(entries[3]["args"], "pytest -q tests/test_port.py")
            self.assertTrue(entries[3]["error"])
            self.assertIn("expected 8443", entries[3]["result"])
            self.assertEqual(entries[4]["text"], "Workspace file watcher reloaded configuration.")
            self.assertEqual(entries[5]["tool"], "edit_file")
            self.assertEqual(entries[5]["result"], "Edited /srv/app/config.json")
            self.assertFalse(entries[5]["error"])
            self.assertEqual(entries[6]["text"], "Transient telemetry upload timeout")
            self.assertEqual(entries[7]["tool"], "run_command")
            self.assertEqual(entries[7]["result"], "2 passed in 0.08s")
            self.assertFalse(entries[7]["error"])
            self.assertEqual(entries[-1]["text"], "Updated port to 8443 and all port checks pass.")

    def test_sniff_ignores_claude_and_pi_records(self):
        ns = _load_reader()
        for path in (CLAUDE_TX, PI_TX):
            recs = []
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        recs.append(json.loads(line))
            with self.subTest(fixture=path.name):
                self.assertIsNone(ns["sniff"](recs))


def _load_quota():
    spec = importlib.util.spec_from_file_location("antigravity_quota_py", AGY_DIR / "quota.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class AntigravityQuota(unittest.TestCase):
    def setUp(self):
        self.qpy = _load_quota()

    def _make_exec(self, path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        path.chmod(0o755)
        return str(path)

    def test_parse_structured_groups_and_models(self):
        payload = {
            "status": "SUCCESS",
            "command": {
                "name": "usage",
                "data": {
                    "plan": "Pro",
                    "groups": [
                        {
                            "name": "Gemini Pro",
                            "description": "Models within this group: Gemini 2.5 Pro, Gemini 2.5 Pro Preview (High)",
                            "buckets": [
                                {
                                    "id": "gemini-pro-5h",
                                    "name": "Five Hour Limit",
                                    "window": "5h",
                                    "remaining_fraction": 0.725,
                                    "reset_time": "2026-11-24T16:40:48Z",
                                },
                            ],
                        },
                        {
                            "name": "Gemini Flash",
                            "description": "Models within this group: Gemini 2.5 Flash",
                            "buckets": [
                                {
                                    "id": "flash-5h",
                                    "name": "Five Hour Limit",
                                    "window": "5h",
                                    "remaining_fraction": 0.95,
                                    "reset_time": "2026-11-24T18:00:00Z",
                                },
                                {
                                    "id": "flash-weekly",
                                    "name": "Weekly Limit",
                                    "remaining_fraction": 0.80,
                                    "reset_time": "soon",
                                },
                            ],
                        },
                    ],
                },
            },
        }
        got = self.qpy.parse_antigravity(json.dumps(payload))
        self.assertEqual(got["state"], "ok")
        self.assertEqual(got["plan"], "Pro")
        wins = got["windows"]
        self.assertEqual(len(wins), 3)
        self.assertEqual(wins[0]["id"], "gemini-pro-5h")
        self.assertEqual(wins[0]["label"], "Gemini Pro (5h)")
        self.assertEqual(wins[0]["remainingPct"], 72.5)
        self.assertEqual(wins[0]["usedPct"], 27.5)
        self.assertIsInstance(wins[0]["resetAt"], int)
        self.assertIn("gemini-2.5-pro", wins[0]["models"])
        self.assertEqual(wins[2]["label"], "Gemini Flash · Weekly Limit")
        self.assertEqual(wins[2]["resets"], "soon")
        self.assertNotIn("resetAt", wins[2])

    def test_parse_tsv_fallback_and_error_states(self):
        tsv_payload = {
            "status": "SUCCESS",
            "response": "Gemini Pro\tTwenty Hour Limit\t88%\t2026-11-24T16:40:48Z\nGemini Flash\tTwenty Hour Limit\t100%\t2026-11-24T17:40:13Z\n",
        }
        got = self.qpy.parse_antigravity(json.dumps(tsv_payload))
        self.assertEqual(got["state"], "ok")
        self.assertEqual(len(got["windows"]), 2)
        self.assertEqual(got["windows"][0]["remainingPct"], 88.0)
        self.assertEqual(got["windows"][0]["usedPct"], 12.0)
        self.assertEqual(self.qpy.parse_antigravity('{"error":"Not logged in. Run /login"}'), {"state": "signed-out"})
        self.assertEqual(self.qpy.parse_antigravity('{"response":"No plan found (API key billing)"}'), {"state": "no-plan"})
        self.assertEqual(self.qpy.parse_antigravity("not json")["state"], "unknown")

    def test_missing_state_dir_never_opens_or_runs_binary(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            bin_dir = tmp / "bin"
            sentinel = tmp / "ran"
            self._make_exec(bin_dir / "agy", f"#!/bin/sh\n# antigravity-cli\ntouch {sentinel}\n")
            env = {"PATH": str(bin_dir), "HOME": str(tmp), "HERDR_APP_HOME": str(tmp / "app")}
            with mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(self.qpy, "HOME", str(tmp)), \
                 mock.patch.object(self.qpy, "PATHS", []):
                out = self.qpy.collect_quota({})
                self.assertFalse(out["installed"])
                self.assertEqual(out["state"], "absent")
            self.assertFalse(sentinel.exists())

    def test_fake_binary_without_evidence_is_never_executed(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            (tmp / ".gemini" / "antigravity-cli").mkdir(parents=True)
            bin_dir = tmp / "bin"
            sentinel = tmp / "ran"
            self._make_exec(bin_dir / "agy", f"#!/bin/sh\ntouch {sentinel}\necho hi\n")
            env = {"PATH": str(bin_dir), "HOME": str(tmp), "HERDR_APP_HOME": str(tmp / "app")}
            with mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(self.qpy, "HOME", str(tmp)), \
                 mock.patch.object(self.qpy, "PATHS", []):
                out = self.qpy.collect_quota({})
                self.assertFalse(out["installed"])
                self.assertEqual(out["state"], "absent")
            self.assertFalse(sentinel.exists())

    def test_verified_binary_runs_and_config_file_overrides_work(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            state_dir = tmp / "custom-state"
            state_dir.mkdir(parents=True)
            app_home = tmp / "app"
            app_home.mkdir(parents=True)
            bin_path = tmp / "bin" / "custom-cli"
            sample = json.dumps({
                "status": "SUCCESS",
                "command": {
                    "name": "usage",
                    "data": {
                        "groups": [{
                            "name": "Gemini Pro",
                            "description": "Models within this group: Gemini 2.5 Pro",
                            "buckets": [{
                                "id": "pro-5h",
                                "window": "5h",
                                "remaining_fraction": 0.6,
                                "reset_time": "2026-11-24T12:00:00Z",
                            }],
                        }],
                    },
                },
            })
            self._make_exec(bin_path, f"#!/bin/sh\n# remaining_fraction cloud_code_endpoint\nprintf '%s\\n' {json.dumps(sample)}\n")
            (app_home / "antigravity.json").write_text(json.dumps({
                "dir": str(state_dir),
                "bin": str(bin_path),
                "name": "Custom CLI",
            }), encoding="utf-8")
            env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp), "HERDR_APP_HOME": str(app_home)}
            with mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(self.qpy, "HOME", str(tmp)), \
                 mock.patch.object(self.qpy, "PATHS", []):
                out = self.qpy.collect_quota({})
                self.assertTrue(out["installed"])
                self.assertEqual(out["state"], "ok")
                self.assertEqual(out["name"], "Custom CLI")
                self.assertEqual(len(out["windows"]), 1)
                self.assertEqual(out["windows"][0]["remainingPct"], 60.0)
                self.assertIn("custom-cli", out["match"]["bins"])

    def test_parse_groups_emits_vendor_stripped_and_codename_model_tags(self):
        payload = {
            "status": "SUCCESS",
            "command": {
                "name": "usage",
                "data": {
                    "groups": [
                        {
                            "name": "Third-Party Models",
                            "description": "Models within this group: Vendor ModelX 5.2 (Max), Vendor ModelX 5.2 (Medium), Vendor ModelY 5.5 (High)",
                            "buckets": [{"id": "3p-20h", "window": "20h", "remaining_fraction": 0.92}],
                        },
                        {
                            "name": "Codename Flash",
                            "description": "Models within this group: Gemini 4 Starlight (High), Gemini 4 Starlight (Medium)",
                            "buckets": [{"id": "starlight-20h", "window": "20h", "remaining_fraction": 0.98}],
                        },
                        {
                            "name": "Standard Tiers",
                            "description": "Models within this group: Gemini 2.5 Flash, Gemini 2.5 Pro",
                            "buckets": [{"id": "std-20h", "window": "20h", "remaining_fraction": 0.95}],
                        },
                    ],
                },
            },
        }
        got = self.qpy.parse_antigravity(json.dumps(payload))
        self.assertEqual(got["state"], "ok")
        by_id = {w["id"]: w["models"] for w in got["windows"]}
        self.assertIn("vendor-modelx-5.2", by_id["3p-20h"])
        self.assertIn("modelx-5.2", by_id["3p-20h"])
        self.assertIn("modely-5.5", by_id["3p-20h"])
        self.assertIn("gemini-4-starlight", by_id["starlight-20h"])
        self.assertIn("starlight", by_id["starlight-20h"])
        self.assertIn("gemini-2.5-flash", by_id["std-20h"])
        self.assertNotIn("flash", by_id["std-20h"])
        self.assertNotIn("pro", by_id["std-20h"])

    def test_timeout_kills_process_group_and_returns_unknown(self):
        import time
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            state_dir = tmp / "state"
            state_dir.mkdir(parents=True)
            app_home = tmp / "app"
            app_home.mkdir(parents=True)
            pid_file = tmp / "child.pid"
            bin_path = tmp / "bin" / "slow-cli"
            self._make_exec(
                bin_path,
                "#!/bin/sh\n# remaining_fraction cloud_code_endpoint\n"
                f"sleep 30 &\necho $! > {pid_file}\nwait\n",
            )
            (app_home / "antigravity.json").write_text(json.dumps({
                "dir": str(state_dir),
                "bin": str(bin_path),
                "name": "Slow CLI",
            }), encoding="utf-8")
            env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp), "HERDR_APP_HOME": str(app_home)}
            with mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(self.qpy, "HOME", str(tmp)), \
                 mock.patch.object(self.qpy, "PATHS", []), \
                 mock.patch.object(self.qpy, "CMD_TIMEOUT", 0.4):
                out = self.qpy.collect_quota({})
            self.assertEqual(out["state"], "unknown")
            self.assertIn("too long", out["why"])
            self.assertTrue(pid_file.is_file(), "wrapper did not spawn child process")
            child_pid = int(pid_file.read_text(encoding="utf-8").strip())
            # Child process in the timed-out process group must be terminated (no orphan sleep left behind).
            alive = True
            for _ in range(20):
                try:
                    os.kill(child_pid, 0)
                    time.sleep(0.05)
                except ProcessLookupError:
                    alive = False
                    break
                except PermissionError:
                    alive = False
                    break
            if alive:
                try:
                    os.kill(child_pid, 9)
                except OSError:
                    pass
            self.assertFalse(alive, f"grandchild process {child_pid} leaked after quota timeout")

    def test_parse_models_output_strips_ansi_spinner_and_effort_and_enriches_windows(self):
        raw_models = (
            "Fetching available models...\n"
            "\r\x1b[2K\x1b[36mauto\x1b[0m\tGemini Pro Next\n"
            "\r⠋ loading...\r\x1b[Kgemini-pro-coordinator   Gemini Pro Orchestrator\n"
            "starlight-l-tf-xhigh\tGemini 4 Starlight (XHigh)\n"
            "starlight-l-tf-high  Gemini 4 Starlight (High)\n"
            "modelx-5.2-medium\tVendor ModelX 5.2 (Medium)\n"
            "modelx-5.2-max   Vendor ModelX 5.2 (Max)\n"
        )
        parsed = self.qpy.parse_models_output(raw_models)
        self.assertEqual(parsed, {
            "auto": "Gemini Pro Next",
            "gemini-pro-coordinator": "Gemini Pro Orchestrator",
            "starlight-l-tf-xhigh": "Gemini 4 Starlight",
            "starlight-l-tf-high": "Gemini 4 Starlight",
            "modelx-5.2-medium": "Vendor ModelX 5.2",
            "modelx-5.2-max": "Vendor ModelX 5.2",
        })

        payload = {
            "status": "SUCCESS",
            "command": {
                "name": "usage",
                "data": {
                    "groups": [
                        {
                            "name": "Gemini Pro Next",
                            "description": "Models within this group: Gemini Pro Next, Gemini Pro Orchestrator",
                            "buckets": [{"id": "pro-next-20h", "window": "20h", "remaining_fraction": 0.95}],
                        },
                        {
                            "name": "Gemini Flash",
                            "description": "Models within this group: Gemini 4 Starlight",
                            "buckets": [{"id": "flash-20h", "window": "20h", "remaining_fraction": 0.98}],
                        },
                        {
                            "name": "Third-Party Models",
                            "description": "Models within this group: Vendor ModelX 5.2",
                            "buckets": [{"id": "3p-20h", "window": "20h", "remaining_fraction": 0.80}],
                        },
                    ],
                },
            },
        }
        got = self.qpy.parse_antigravity(json.dumps(payload))
        self.qpy.enrich_windows_with_models(got["windows"], parsed)
        by_id = {w["id"]: w["models"] for w in got["windows"]}
        self.assertIn("auto", by_id["pro-next-20h"])
        self.assertIn("gemini-pro-coordinator", by_id["pro-next-20h"])
        self.assertNotIn("starlight-l-tf-high", by_id["pro-next-20h"])
        self.assertIn("starlight-l-tf-high", by_id["flash-20h"])
        self.assertIn("starlight-l-tf", by_id["flash-20h"])
        self.assertNotIn("auto", by_id["flash-20h"])
        self.assertIn("modelx-5.2-medium", by_id["3p-20h"])
        self.assertIn("modelx-5.2-max", by_id["3p-20h"])
        self.assertIn("modelx-5.2", by_id["3p-20h"])

    def test_models_disk_cache_hit_skips_cli_and_failure_falls_back_cleanly(self):
        import time
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            state_dir = tmp / "state"
            state_dir.mkdir(parents=True)
            app_home = tmp / "app"
            app_home.mkdir(parents=True)
            count_file = tmp / "models_count"
            bin_path = tmp / "bin" / "custom-cli"
            sample = json.dumps({
                "status": "SUCCESS",
                "command": {
                    "name": "usage",
                    "data": {
                        "groups": [
                            {
                                "name": "Gemini Pro Next",
                                "description": "Models within this group: Gemini Pro Next, Gemini Pro Orchestrator",
                                "buckets": [{"id": "pro-next-20h", "window": "20h", "remaining_fraction": 0.91}],
                            },
                            {
                                "name": "Gemini Flash",
                                "description": "Models within this group: Gemini 4 Starlight",
                                "buckets": [{"id": "flash-20h", "window": "20h", "remaining_fraction": 0.97}],
                            },
                        ],
                    },
                },
            })
            models_started = tmp / "models.started"
            usage_started = tmp / "usage.started"
            overlap_file = tmp / "concurrent.ok"
            script = (
                "#!/bin/sh\n"
                "# remaining_fraction cloud_code_endpoint\n"
                'if [ "$1" = "models" ]; then\n'
                f"  echo x >> {count_file}\n"
                f"  : > {models_started}\n"
                "  i=0\n"
                f"  while [ ! -f {usage_started} ] && [ $i -lt 50 ]; do sleep 0.02; i=$((i+1)); done\n"
                f"  [ -f {usage_started} ] && echo models >> {overlap_file}\n"
                "  printf '\\r\\033[2Kauto\\tGemini Pro Next\\n'\n"
                "  printf 'gemini-pro-coordinator  Gemini Pro Orchestrator\\n'\n"
                "  printf 'starlight-l-tf-high\\tGemini 4 Starlight (High)\\n'\n"
                "  exit 0\n"
                "fi\n"
                f": > {usage_started}\n"
                "i=0\n"
                f"while [ ! -f {models_started} ] && [ $i -lt 50 ]; do sleep 0.02; i=$((i+1)); done\n"
                f"[ -f {models_started} ] && echo usage >> {overlap_file}\n"
                f"printf '%s\\n' {json.dumps(sample)}\n"
            )
            self._make_exec(bin_path, script)
            (app_home / "antigravity.json").write_text(json.dumps({
                "dir": str(state_dir),
                "bin": str(bin_path),
                "name": "Custom CLI",
            }), encoding="utf-8")
            env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp), "HERDR_APP_HOME": str(app_home)}

            # Cold cache: runs usage + models concurrently and populates cache.
            with mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(self.qpy, "HOME", str(tmp)), \
                 mock.patch.object(self.qpy, "PATHS", []):
                first = self.qpy.collect_quota({})
            self.assertEqual(first["state"], "ok")
            by_id = {w["id"]: w["models"] for w in first["windows"]}
            self.assertIn("auto", by_id["pro-next-20h"])
            self.assertIn("gemini-pro-coordinator", by_id["pro-next-20h"])
            self.assertIn("starlight-l-tf-high", by_id["flash-20h"])
            self.assertIn("starlight-l-tf", by_id["flash-20h"])
            self.assertEqual(len(count_file.read_text(encoding="utf-8").splitlines()), 1)
            self.assertEqual(
                set(overlap_file.read_text(encoding="utf-8").splitlines()),
                {"models", "usage"},
                "usage and models should run concurrently when cache is cold",
            )

            # Warm cache: skips invoking `models` entirely while preserving mapped IDs.
            with mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(self.qpy, "HOME", str(tmp)), \
                 mock.patch.object(self.qpy, "PATHS", []):
                second = self.qpy.collect_quota({})
            self.assertEqual(second["state"], "ok")
            by_id_2 = {w["id"]: w["models"] for w in second["windows"]}
            self.assertIn("auto", by_id_2["pro-next-20h"])
            self.assertIn("gemini-pro-coordinator", by_id_2["pro-next-20h"])
            self.assertEqual(len(count_file.read_text(encoding="utf-8").splitlines()), 1)

            # Failure fallback: if `models` fails or times out, usage windows are still returned cleanly.
            app_home_fail = tmp / "app_fail"
            app_home_fail.mkdir(parents=True)
            fail_bin = tmp / "bin" / "fail-models-cli"
            fail_script = (
                "#!/bin/sh\n"
                "# remaining_fraction cloud_code_endpoint\n"
                'if [ "$1" = "models" ]; then\n'
                "  echo 'unknown subcommand: models' >&2\n"
                "  exit 2\n"
                "fi\n"
                f"printf '%s\\n' {json.dumps(sample)}\n"
            )
            self._make_exec(fail_bin, fail_script)
            (app_home_fail / "antigravity.json").write_text(json.dumps({
                "dir": str(state_dir),
                "bin": str(fail_bin),
                "name": "Custom CLI",
            }), encoding="utf-8")
            env_fail = {"PATH": "/usr/bin:/bin", "HOME": str(tmp), "HERDR_APP_HOME": str(app_home_fail)}
            with mock.patch.dict(os.environ, env_fail, clear=True), \
                 mock.patch.object(self.qpy, "HOME", str(tmp)), \
                 mock.patch.object(self.qpy, "PATHS", []):
                fallback = self.qpy.collect_quota({})
            self.assertEqual(fallback["state"], "ok")
            self.assertEqual(len(fallback["windows"]), 2)
            self.assertIn("gemini-pro-next", fallback["windows"][0]["models"])


if __name__ == "__main__":
    unittest.main()
