"""Tests never touch the real data/ or conversations/ folders (a test entry once got replayed in a live run)."""
import os, tempfile
_tmp = tempfile.mkdtemp(prefix="harness-tests-")
os.environ.setdefault("HARNESS_DATA", os.path.join(_tmp, "data"))
os.environ.setdefault("HARNESS_CONVERSATIONS", os.path.join(_tmp, "conversations"))
os.makedirs(os.environ["HARNESS_DATA"], exist_ok=True)
os.makedirs(os.environ["HARNESS_CONVERSATIONS"], exist_ok=True)
