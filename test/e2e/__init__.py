"""End-to-end tests: they drive a real, isolated Herdr window with injected keys and clicks.

Two tiers, by file name: quick_*.py is what has broken before (run it after every change to keys or the Hotkeys tab),
full_*.py is the whole scenario matrix (run it before a merge). `python3 test/run.py e2e-quick` and
`python3 test/run.py e2e` run them. No file here is named test_*.py, so the unit suite
(`python3 -m unittest discover -s test`) never loads this folder, with or without a driver.

Run directly, every test here skips unless the environment names a driver command (see harness.py and
docs/develop.md).
"""
