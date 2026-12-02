#!/usr/bin/env python3
"""The test tiers, behind one command: `python3 test/run.py [tier] [names...]`.

    quick      the unit test files that cover what changed since HEAD (the default)
    unit       every unit test file (test/test_*.py), each in its own process, several at once
    e2e-quick  test/e2e/quick_*.py on a real window: what has broken before
    e2e        test/e2e/full_*.py on a real window: the whole scenario matrix
    full       unit, then e2e-quick and e2e on one window

Names narrow a tier to the files whose name holds one of them: `unit ob_quotas layout`, `e2e hotkeys_unset`.

The unit tiers need no Herdr window and never load test/e2e. The e2e tiers need a driver (VAULTR_E2E_DRIVER, see
docs/develop.md); without one they stop with an error, so a green run always means the tests ran.
"""
import argparse
import concurrent.futures
import glob
import os
import re
import subprocess
import sys
import time

TEST = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TEST)
DRIVER_ENV = "VAULTR_E2E_DRIVER"
TIERS = ("quick", "unit", "e2e-quick", "e2e", "full")
E2E_PREFIX = {"e2e-quick": ("quick_",), "e2e": ("full_",), "full": ("quick_", "full_")}

# Guards that read the whole tree (kit copies, syntax, imports, nothing personal): `quick` always runs them.
ALWAYS = ("test_references.py", "test_repo.py")
# A change here can change what a key press does in the real app: `quick` says to run e2e-quick next.
E2E_PATHS = ("mods/ob-settings/", "mods/ob-menu/", "keys/", "test/e2e/")


def unit_files():
    return sorted(os.path.basename(p) for p in glob.glob(os.path.join(TEST, "test_*.py")))


def e2e_modules(prefixes):
    """The e2e files of a tier, as module names; quick_ before full_, so the short ones fail first."""
    names = [os.path.basename(p)[:-3] for p in glob.glob(os.path.join(TEST, "e2e", "*.py"))]
    return [f"e2e.{n}" for pre in prefixes for n in sorted(names) if n.startswith(pre)]


def narrow(items, names):
    return [i for i in items if any(n in i for n in names)] if names else list(items)


# ---------------------------------------------------------------- what a change touches
def needles(path, kit_names):
    """The words a unit test file mentions when it covers `path` (a repo path). None: every file covers it."""
    parts = path.split("/")
    name = parts[-1]
    if parts[0] == "test":
        if len(parts) == 2 and name.startswith("test_") and name.endswith(".py"):
            return [name]
        if len(parts) > 2 and parts[1] == "e2e":
            return ["e2e"]
        return None  # home_guard.py, run.py, fixtures: anything may depend on them
    if parts[0] == "kit":
        return None  # every mod holds a copy
    if parts[0] == "mods" and len(parts) > 2:
        kit_copy = parts[1].startswith("ob-") and (parts[2] == "icons" or (len(parts) == 3 and name in kit_names))
        return None if kit_copy else [parts[1]]
    if name.endswith(".md"):
        return []
    return [name]


def covering(changed, texts, kit_names):
    """changed: repo paths; texts: {unit test file: its text}. -> the sorted files to run for that change."""
    picked = {f for f in ALWAYS if f in texts}
    for path in changed:
        words = needles(path, kit_names)
        if words is None:
            return sorted(texts)
        for word in words:
            if word in texts:
                picked.add(word)
            pat = re.compile(r"(?<![\w-])" + re.escape(word) + r"(?![\w-])")
            picked.update(f for f, text in texts.items() if pat.search(text))
    return sorted(picked)


def changed_paths(since):
    """Files that differ from `since` in the working tree, plus new untracked ones. None when git cannot say."""
    try:
        run = lambda *a: subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True, check=True).stdout
        out = run("diff", "--name-only", since, "--") + run("ls-files", "--others", "--exclude-standard")
    except (OSError, subprocess.CalledProcessError):
        return None
    return sorted({p for p in out.splitlines() if p})


def read_tests():
    texts = {}
    for name in unit_files():
        with open(os.path.join(TEST, name), encoding="utf-8") as f:
            texts[name] = f.read()
    return texts


def kit_file_names():
    return {os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "kit", "*.js"))}


# ---------------------------------------------------------------- running
def child_env():
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def run_unit_file(name, pattern):
    """One unit test file in its own process. -> (name, state, tests, seconds, output); state: ok, none, FAIL."""
    cmd = [sys.executable, "-W", "error::ResourceWarning", "-m", "unittest", name[:-3]]
    if pattern:
        cmd += ["-k", pattern]
    start = time.monotonic()
    res = subprocess.run(cmd, cwd=TEST, env=child_env(), capture_output=True, text=True)
    out = res.stdout + res.stderr
    ran = re.search(r"^Ran (\d+) tests? in", out, re.M)
    tests = int(ran.group(1)) if ran else 0
    if ran and tests == 0 and res.returncode in (0, 5):
        state = "none"  # -k matched nothing in this file
    elif res.returncode == 0 and "ResourceWarning" not in out:
        state = "ok"
    else:
        state = "FAIL"
    return name, state, tests, time.monotonic() - start, out


def run_unit(files, jobs, pattern, out=sys.stdout):
    """-> True when every file passed. Prints one line per file as it ends, then the output of each failure."""
    start = time.monotonic()
    width = max(len(f) for f in files)
    failed, total = [], 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        for done in concurrent.futures.as_completed([pool.submit(run_unit_file, f, pattern) for f in files]):
            name, state, tests, secs, text = done.result()
            total += tests
            if state == "FAIL":
                failed.append((name, text))
            if state != "none":
                print(f"  {state:<5}{name:<{width}}  {tests:>4} tests  {secs:6.1f}s", file=out, flush=True)
    for name, text in failed:
        print(f"\n---------- {name}\n{text.rstrip()}", file=out)
    took = time.monotonic() - start
    verdict = f"FAILED: {', '.join(n for n, _ in failed)}" if failed else "ok"
    print(f"{verdict} ({total} tests in {len(files)} files, {took:.0f}s)", file=out, flush=True)
    return not failed


def run_e2e(modules, pattern):
    """The e2e files in one process, so they share one window. Output goes straight through."""
    cmd = [sys.executable, "-m", "unittest", "-v", *modules]
    if pattern:
        cmd += ["-k", pattern]
    return subprocess.run(cmd, cwd=TEST, env=child_env()).returncode == 0


def main(argv=None, out=sys.stdout):
    ap = argparse.ArgumentParser(prog="test/run.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tier", nargs="?", default="quick", choices=TIERS)
    ap.add_argument("names", nargs="*", help="run only the files whose name holds one of these")
    ap.add_argument("-k", dest="pattern", help="run only the tests that match (as `python3 -m unittest -k`)")
    ap.add_argument("-j", "--jobs", type=int, default=min(8, os.cpu_count() or 2), help="unit test files at once")
    ap.add_argument("--since", default="HEAD", help="quick: compare the working tree with this commit (default HEAD)")
    ap.add_argument("-n", "--list", action="store_true", help="print what would run and stop")
    args = ap.parse_args(argv)
    say = lambda *a: print(*a, file=out, flush=True)

    units, e2e, hints = [], [], []
    if args.tier == "quick":
        changed = changed_paths(args.since)
        if changed is None:
            say(f"quick: git cannot compare with {args.since}; running every unit test file")
            units = unit_files()
        elif not changed:
            say(f"quick: nothing differs from {args.since}. `python3 test/run.py unit` runs every unit test file.")
            return 0
        else:
            units = covering(changed, read_tests(), kit_file_names())
            say(f"quick: {len(changed)} changed since {args.since}; {len(units)} of {len(unit_files())} unit test files cover them")
            mods = sorted({p.split("/")[1] for p in changed if p.startswith("mods/") and p.count("/") > 1
                           and os.path.isdir(os.path.join(ROOT, "mods", p.split("/")[1]))})
            if mods:
                hints.append("next: " + " && ".join(f"herdr-app check mods/{m}" for m in mods))
            if any(p.startswith(E2E_PATHS) for p in changed):
                hints.append("next: python3 test/run.py e2e-quick   (keys or the Hotkeys tab changed; needs a driver)")
    elif args.tier in ("unit", "full"):
        units = unit_files()
    units = narrow(units, args.names)
    if args.tier in E2E_PREFIX:
        e2e = narrow(e2e_modules(E2E_PREFIX[args.tier]), args.names)

    if args.list:
        for item in units + e2e:
            say(item)
        return 0
    if not units and not e2e:
        say(f"{args.tier}: no test file matches {' '.join(args.names)}")
        return 2
    if e2e and not os.environ.get(DRIVER_ENV, "").strip():
        say(f"{args.tier}: {DRIVER_ENV} is not set, and these tests drive a real window (docs/develop.md, \"The driver contract\").")
        return 2

    if units and not run_unit(units, args.jobs, args.pattern, out):
        return 1
    if e2e and not run_e2e(e2e, args.pattern):
        return 1
    for hint in hints:
        say(hint)
    return 0


if __name__ == "__main__":
    sys.exit(main())
