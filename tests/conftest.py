"""Tests never touch the real data/ or conversations/ folders (a test entry once got replayed in a live run)."""
import os, tempfile
_tmp = tempfile.mkdtemp(prefix="harness-tests-")
os.environ.setdefault("HARNESS_DATA", os.path.join(_tmp, "data"))
os.environ.setdefault("HARNESS_CONVERSATIONS", os.path.join(_tmp, "conversations"))
os.makedirs(os.environ["HARNESS_DATA"], exist_ok=True)
os.makedirs(os.environ["HARNESS_CONVERSATIONS"], exist_ok=True)
for _k, _d in (("HARNESS_WORKSPACE", "workspace"), ("HARNESS_PRODUCTS", "products"), ("HARNESS_MOLDS", "molds"),
               ("HARNESS_LEDGER", "ledger"), ("HARNESS_GATE_CSV", "gate/release-gate.csv")):
    os.environ.setdefault(_k, os.path.join(_tmp, _d))
# Tests never reach GitHub: the GitHub App settings from a developer's .env are removed for the test session
# (19 Dec 2026: with them loaded, a test created a real repository, binilemma-factory/p-test-fac).
for _k in ("GITHUB_APP_ID", "GITHUB_APP_KEY_PATH", "GITHUB_ORG"):
    os.environ.pop(_k, None)
