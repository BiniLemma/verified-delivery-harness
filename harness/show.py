"""Print the last events the front door recorded: python -m harness.show [N]"""
import json, sqlite3, sys, time
from .store import _DB

n = int(sys.argv[1]) if len(sys.argv) > 1 else 20
c = sqlite3.connect(_DB)
for at, kind, body in reversed(c.execute("SELECT at, kind, body FROM events ORDER BY id DESC LIMIT ?", (n,)).fetchall()):
    b = json.loads(body)
    if kind == "http_in":
        b = {"auth": b.get("auth"), "body": (b.get("body") or "")[:160]}
    print(time.strftime("%H:%M:%S", time.localtime(at)), kind, json.dumps(b)[:300])
