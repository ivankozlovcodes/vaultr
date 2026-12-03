# Develop

```text
layouts/vaultr.json          the Herdr layout: four side stacks + center column + 0 px background scanner
layouts/vaultr.svg           layout preview icon
keys/vaultr-keys.json        default keybindings (layout:vaultr, mod:ob-sessions); ctrl maps to cmd on macOS
kit/                         shared mod foundation: kit.js, provider.js, pure rule modules, icons/, sync.sh
mods/ob-*/                   the 19 Vaultr mods (each gets synced copies of kit/*.js and kit/icons/*.svg)
mods/ob-feed/providers/      agent provider folders (<id>/{manifest.json,scan.py,reader.py[,quota.py]}) + index.json
mods/insights/               usage dashboard over local coding-agent transcripts (Node indexer)
mods/obsidian/               Notes panel and daily notes against a configured Obsidian vault
install.sh                   installer, layout updater, key merger, activator, and uninstaller
test/                        Python unittest suite (home_guard.py isolates HOME and HERDR_APP_HOME; run.py runs the tiers)
test/e2e/                    end-to-end tests on a real window: quick_*.py, full_*.py, harness, exploratory runner
```

## Rules

- **Kit is the single source**: edit `kit/kit.js`, `kit/*.js`, or `kit/icons/`, then run `./kit/sync.sh`. Never edit a
  mod's synced copies directly.
- **Provider boundary**: all provider discovery, Python assembly, script execution, and feed-bucket reads live in
  `kit/provider.js` and `mods/ob-feed/providers/`. Other `kit/*.js` and `mods/ob-*` files never name a provider, invoke
  `python3`/`bash`/`sh`/`node`, or read raw `ob.subagents` buckets (`test/test_provider_boundaries.py`).
- **Draggable panels**: look up views strictly by layout `id` or `mod` name (`findNode`, `stackOf`, `viewInfo`,
  `isShown`, `openPlan`), never by stack id or child index (`test/test_layout.py`).
- **Shared vs panel-local state**: cross-panel state (`ob.hidden`, `ob.dismissed`, `ob.history`, `ob.settings`,
  `ob.bookmarks`, `ob.subagents`, `ob.quotas`) lives in Herdr's `shared` only (`test/test_kit_shared.py`). Panel-local
  view state uses `lsGet`/`lsSet` (`localStorage`). Never call `setShared` inside `render` or state getters.
- **Always-running `0 px` blocks**: keep them explicit and outside hideable nodes
  (`test_always_running_blocks_stay_visible_and_are_explicit` in `test/test_layout.py`, currently `{"ob-feed-scan"}`).
- **Nothing personal**: no personal paths, names, e-mail addresses, host names, or internal-only tool names in code,
  tests, or docs (`test/test_repo.py`). Every external file read or command run by a mod is listed in `README.md`.
- **Commits and tests**: Conventional Commits (`type(scope): description`). For any bug fix, add a failing test first,
  then fix the bug until green.

Detailed checklists for adding a new panel or provider are in [AGENTS.md](../AGENTS.md) and [README.md](../README.md).

## Where data lives

- **Herdr app folder**: `~/.config/herdr-app` (or `$HERDR_APP_HOME`).
  - `layouts/vaultr.json`: user's own editable copy of the layout (never linked unless `./install.sh --link` is used).
  - `vaultr-layout.installed.json`: snapshot of the last installed repo layout, used by `install.sh` to update untouched
    copies in place and insert new repo nodes into customized copies without restoring deleted panels.
  - `vaultr-keys.owned.json`: tracks Vaultr-managed chords in `keys.json` so user edits and removals survive reinstall.
  - `obsidian.json`: user's Obsidian vault path (set in Settings → Vault).
  - `feedback.json`: user's feedback bundle folder (set in Settings → Feedback); staged captures use `data/ob-feedback/`.
  - `antigravity.json` (optional): local overrides (`dir`, `bin`, `name`, `apps`, `bins`) for `providers/antigravity/quota.py`.
  - `shared.json`: Herdr-persisted cross-panel `shared` state.
  - Never edit `~/.config/herdr-app/layouts/.state/`.
- **Test isolation**: every file in `test/` imports `home_guard` first, pointing `HOME` and `HERDR_APP_HOME` at a temp
  folder with a stub `herdr-app` that only logs calls.

## Tests

Tests come in tiers. One command runs each: `python3 test/run.py <tier>`.

| Tier | What runs | Needs | Takes | Run it |
|---|---|---|---|---|
| `quick` (the default) | the unit test files that cover what changed since HEAD, plus the two tree-wide guards (`test_repo.py`, `test_references.py`) | nothing | from about 15 seconds (the two guards) up to the `unit` time, when `kit/` or many mods changed | after every change |
| `unit` | every unit test file (`test/test_*.py`), each in its own process, several at once | nothing | about a minute | before a commit |
| `e2e-quick` | `test/e2e/quick_*.py`: what has broken before, on a real window | a driver | about 2 minutes, one app start | after a change to keys or the Hotkeys tab |
| `e2e` | `test/e2e/full_*.py`: the whole Hotkeys matrix and agent naming | a driver | about 9 minutes | before a merge to `main` |
| `full` | `unit`, then `e2e-quick` and `e2e` on one window | a driver | about 11 minutes | before a merge to `main` or a release |

- A tier is a set of files: `test/test_*.py` is unit, `test/e2e/quick_*.py` is e2e-quick, `test/e2e/full_*.py` is e2e.
  The unit tiers never load `test/e2e/`, with or without a driver in the environment.
- Names after the tier narrow it to the files whose name holds one of them, and `-k` picks tests as `unittest` does:
  `python3 test/run.py unit layout keys`, `python3 test/run.py e2e hotkeys_unset`,
  `python3 test/run.py e2e-quick -k test_unbound_chord`.
- `-n` prints what a tier would run. `-j N` sets how many unit test files run at once (default: one per core, at most
  eight). `--since main` makes `quick` compare with `main` instead of HEAD.
- The e2e tiers stop with an error when `VAULTR_E2E_DRIVER` is not set: they never skip, so a green run means the
  tests ran. The unit tiers fail a file that prints a `ResourceWarning`.
- Tests that run JS under node share `test/node_stub.py` (`call_module`, `run_module`, `local_imports`,
  `KIT_HELPERS_JS`).
- The test files stay plain `unittest`: `python3 -m unittest discover -s test` runs the unit suite in one process,
  and `python3 -m unittest discover -s test/e2e -t test -p 'quick_*.py'` one e2e tier.

### Quick prototyping

The loop while a change is in progress. It needs no Herdr window for the tests, and no full e2e run.

1. After a `kit/` edit: `./kit/sync.sh`.
2. `python3 test/run.py`. It picks the unit test files by what changed: a mod's files select the tests that name that
   mod, a `kit/` file selects every unit file, and the two guards always run. It ends with the next commands to run.
3. `herdr-app check mods/<name>` for each mod touched (the runner prints the line).
4. Only when the change touches keys or the Hotkeys tab (`keys/`, `mods/ob-settings/`, `mods/ob-menu/`,
   `test/e2e/`), and a driver is at hand: `VAULTR_E2E_DRIVER=<driver> python3 test/run.py e2e-quick`. For one
   scenario add `-k <test name>`.
5. Before the commit: `python3 test/run.py unit`.

`quick` selects by name, so it can miss a test that covers a file without naming its mod. That is why the commit
waits for `unit`, and the merge for the full run.

### Full run

Before a merge to `main` and before a release. With a driver:

```bash
VAULTR_E2E_DRIVER=<driver> python3 test/run.py full
```

It runs every unit test file, then `quick_*.py` and `full_*.py` on one window, and stops at the first tier that
fails. Without a driver the same checks run in two places: `python3 test/run.py unit` here, and
`python3 test/run.py e2e-quick` and `python3 test/run.py e2e` on the machine that has one.

The other release checks match `.github/workflows/check.yml`:

```bash
# Validate JSON manifests, layout, and keys
for f in layouts/*.json keys/*.json mods/*/mod.json; do python3 -m json.tool "$f" >/dev/null; done

# Installer smoke test in a scratch folder
app_dir="$(mktemp -d)" && HERDR_APP_HOME="$app_dir" ./install.sh && HERDR_APP_HOME="$app_dir" ./install.sh --uninstall && rm -rf "$app_dir"
```

After a change to the harness, to the page object (`test/e2e/hotkeys.py`) or to how keys are captured, also give the
exploratory runner a time box (see "Exploratory runner").

## End-to-end tests

`test/e2e/` drives a real Herdr window with injected keys and clicks and checks what really happened: the text of
`keys.json`, what the app reports for `keys()`, which overlays are open, which layout nodes are hidden, how many tabs
there are. Unit tests cannot see a chord that the app runs before a mod gets the key press; these can.

The tests need a driver: a command that starts a throwaway Herdr window with this repo installed and injects input
into it. None ships with the repo. The unit suite never loads `test/e2e/`, so it stays fast with or without one.
Pass the driver on the command line of an e2e run; there is no need to export it.

```bash
# What has broken before: after every change to keys or the Hotkeys tab (about 2 minutes, one app start)
VAULTR_E2E_DRIVER=<driver> python3 test/run.py e2e-quick

# The whole matrix and agent naming (about 9 minutes; see test/e2e/MATRIX.md), or some of its files
VAULTR_E2E_DRIVER=<driver> python3 test/run.py e2e
VAULTR_E2E_DRIVER=<driver> python3 test/run.py e2e hotkeys_unset agent_naming

# One scenario
VAULTR_E2E_DRIVER=<driver> python3 test/run.py e2e-quick -k test_unbound_chord

# Seeded exploratory runner (time-boxed, resumable, shrinks failures)
VAULTR_E2E_DRIVER=<driver> PYTHONPATH=test python3 -m e2e.explore --duration 1800 --mode mixed --out /tmp/vaultr-explore
VAULTR_E2E_DRIVER=<driver> PYTHONPATH=test python3 -m e2e.explore --duration 1800 --mode mixed --out /tmp/vaultr-explore --resume
VAULTR_E2E_DRIVER=<driver> PYTHONPATH=test python3 -m e2e.explore --out /tmp/vaultr-explore --replay /tmp/vaultr-explore/failures/seed-1/shrunk.json
```

- `VAULTR_E2E_DRIVER`: the driver command (split like a shell line). `VAULTR_E2E_INSTANCE`: the name passed as
  `--instance` (default `vaultr-e2e`). `VAULTR_E2E_START_ARGS`: extra arguments for `start`.
  `VAULTR_E2E_ARTIFACTS`: where a failing test saves a screenshot, `keys.json`, the log and `status`.
- The suite never reads or writes your own Herdr folder: the driver makes a new app home on every `start`, and the
  tests edit only files inside it.

### The driver contract

Every verb takes `--instance <name>`. Output is on stdout.

| Verb | Does | Prints |
|---|---|---|
| `start --repo <dir> --copy` | makes a new app home, runs `<dir>/install.sh` into it, opens the window | one JSON object: `app_home` (required), `app_log`, `fake_home` |
| `stop` | closes the window, removes everything `start` made | |
| `status` | | JSON: `errors`, `error_files`, `app_status` (`overlays`, `zoom`, `layout`, `space`, `tab`, `focused_pane`) |
| `do <command> [args]` | runs an app or mod command, as `herdr-app do` | the command's JSON |
| `ls` | | the app's spaces, tabs and terminals, as `herdr-app ls` |
| `key <combo>` | presses a chord: `ctrl`, `alt`, `shift`, `super` and one key (an X keysym name), joined by `+` | |
| `type <text>` | types text | |
| `click <x> <y>`, `rclick`, `move` | pointer events at window pixels | |
| `drag <x1> <y1> <x2> <y2>`, `scroll <x> <y> up\|down <ticks>` | | |
| `shot <file.png>` | saves the window | |
| `logs --lines <n>` | used only when `start` gave no `app_log` | the app's log (`0`: all of it) |
| `hc <args>` | the terminal core's command line inside the sandbox | |

On Linux a driver can be built from a nested X server (`Xvfb` or `Xephyr`), `herdr-app` started with its own
`HOME`, `HERDR_APP_HOME` and `HC_SESSION`, and XTEST for input.

### How the tests see and click

- **Facts, not pixels.** `harness.py` reads `keys.json`, `layouts/.state/vaultr.json` and `shared.json` from the app
  home, asks `status` and `ls`, and reads what the mods log through their test hooks. A screenshot is saved as
  evidence when a test fails; it is never compared.
- **Where a control is.** The app cannot report element bounds. `kit.js` has `mark(el, id)`: while a mod's
  `locate:on` command is set, each marked element notes its box on every pointer move, and `where:<id>` logs it.
  `App.where(mod, id)` moves the pointer and asks; `App.click_id` clicks the middle of the box. It follows a row
  wherever it moves, at any window size. A mod opts in by passing its commands to `locateCommand()` and wrapping
  its elements that have ids in `mark()` (`ob-settings` and `ob-menu` do). Off by default: no listener is added.
- **What the Hotkeys tab and panels show.** `ob-settings.state[:<action>]` logs the scope, filter, listed rows and
  footer, and one row's keys, warnings and buttons, from the same row model the view draws. `ob-settings.dump:*` logs
  `keys()`. Every Vaultr panel (`ob-sessions`, `ob-agents`, `ob-outline`, `ob-graph`, `ob-switcher`, `ob-quotas`,
  `ob-bookmarks`, `ob-recent`, `ob-search`, `ob-props`, `ob-status`, `ob-pane`) exposes a read-only `state` command;
  `test/e2e/replay.py` replays captured feedback bundles (`python3 -m e2e.replay --bundle <dir> --panel ob-quotas --out <png>`)
  by seeding sanitized payloads via `<mod>.seed:<file>` under `${appHome()}/data/replay/` and collecting `<mod>.state`
  snapshots plus screenshots.
- **What a key press did.** `Effects.of(chord)` presses the chord and returns what changed: `left`, `right` (a side
  column toggled), `switcher`, `settings` (an overlay opened), `tab+`, `tab-`, `pane+`, `zoom+`, `zoom-`.

### Exploratory runner

`test/e2e/explore.py` drives seeded sequences of real actions across Hotkeys (opening/closing, capturing bound and
unbound chords, removing, turning off/on, restoring, switching scopes, filtering, rapid bursts, hand edits) and the
other panels (toggling sidebars, opening views, switching tabs, splitting panes, zooming, bouncing layouts, resizing
dividers). After every step it checks: the app answers `status`; no error files; no JS exceptions in the log;
`keys.json` parses and no `keys.error`; no chord pressed during capture ran a command or closed the dialog; visible
dialog rows match `keys.json`; and `keys()` matches `keys.json`. On a violation it saves the seed, step list,
screenshot, `keys.json`, `status`, and log under `<out>/failures/seed-<N>/`, delta-debugs a shorter `shrunk.json`,
appends to `<out>/findings.jsonl` and `<out>/findings.md`, resets the sandbox, and continues. Runs write progress to
`<out>/state.json` after each seed so `--resume` picks up where an earlier run stopped, and `--replay <file>`
re-runs any saved sequence.

### Adding a scenario

1. Pick the file: `quick_*.py` for something that has broken before and must be checked after every change (keep
   the whole quick path under 3 minutes); `full_*.py` in `test/e2e/` for the rest (keep `test/e2e/MATRIX.md` in sync
   with the Hotkeys scenarios). Never `test_*.py`: the unit suite would load it.
2. Subclass `HotkeysCase` (`hotkeys.py`): each test starts from the fixture `keys.json` (`fixture_keys()`: the
   `global` and `terminal` keys of `fixtures/base-keys.json` plus `keys/vaultr-keys.json`), with the dialog open on
   Hotkeys. Use the page object (`self.hk.add_key`, `remove`, `restore`, `scope`, `filter`, ...): it clicks the
   real controls and presses real keys.
3. Check every edit three ways: `self.edited(removed=[...], added=[...])` (the file changed by exactly these
   lines), `self.hk.row(action)` (the dialog shows it without reopening), and `self.assertEffect(chord, {...})`
   with the dialog closed (the app obeys).
4. Write the docstring as `scenario | what is asserted`. A scenario that fails is a product bug: fix the product,
   do not loosen the assertion.

## Trying a change

- `install.sh` symlinks `mods/*` into `~/.config/herdr-app/mods/`, so editing a mod file reloads live in Herdr. If a
  change does not appear, bounce the layout:
  ```bash
  herdr-app do layout.switch --name main && herdr-app do layout.switch --name vaultr
  ```
- To test edits to `layouts/vaultr.json` live, symlink it temporarily (backs up any customized copy first):
  ```bash
  ./install.sh --link
  # afterwards, return to a normal copy:
  ./install.sh
  ```
- Inspect live mod/layout errors with `herdr-app status` (a broken mod keeps the last good version and writes
  `<name>.error`).
- Never start a second `herdr-app` window, and never run `herdr-app` or `install.sh` with a changed `HOME`. Use
  `HERDR_APP_HOME=<scratch> ./install.sh` to test installer behaviour safely.

## Releasing

1. Move entries under `## Unreleased` in [CHANGELOG.md](../CHANGELOG.md) into a new `## X.Y.Z` section.
2. Run the full run above ("Full run") on a clean `main`.
3. Commit the changelog update, create an annotated tag, and push:
   ```bash
   git tag -a vX.Y.Z -m "vX.Y.Z"
   git push origin main --follow-tags
   ```
