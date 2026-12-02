"""End-to-end tests: they drive a real, isolated Herdr window with injected keys and clicks.

Every test here skips unless the environment names a driver command (see harness.py and docs/develop.md), so
`python3 -m unittest discover -s test` stays fast and green on a machine without one.
"""
