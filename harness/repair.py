"""Re-decide tickets that were handled while order lines were misread (every one became "already_refunded"):
python -m harness.repair <product_id>
Clears their stored decisions and runs them again with each ticket's own virtual time. Money calls keep their
idempotency keys, so nothing can be paid twice."""
import asyncio, json, sqlite3, sys
from . import store
from .desk import _db, kv_get
from .server import desk_for


async def main(pid):
    c = sqlite3.connect(store._DB)
    rows = c.execute("SELECT request_id, payload, result FROM deliveries WHERE product_id=? ORDER BY at", (pid,)).fetchall()
    redo = [(r, json.loads(p), json.loads(res)) for r, p, res in rows if "already_refunded" in res]
    vnow = {}
    for (b,) in c.execute("SELECT body FROM events WHERE kind='deliver'"):
        e = json.loads(b); vnow[e.get("request_id")] = e.get("virtual_now")
    done = set()
    for (b,) in c.execute("SELECT body FROM events WHERE kind='repair'"):
        done.add(json.loads(b).get("request_id"))
    redo = [x for x in redo if x[0] not in done]          # never re-decide a ticket twice
    print(f"{len(redo)} tickets to re-decide ({len(done)} already repaired, skipped)")
    d = _db()
    for rid, payload, res in redo:
        tid = str(payload.get("ticket_id"))
        d.execute("DELETE FROM kv WHERE k=? OR k LIKE ?", (f"{pid}:ticket:{tid}", f"{pid}:decision:{payload.get('order_id')}:%"))
        d.commit()
        try:
            new = await (await desk_for(pid)).ticket(payload, vnow.get(rid) or "")
            store.log_event("repair", {"request_id": rid, "ticket_id": tid, "result": new})
            print(tid, "->", new["summary"])
        except Exception as e:
            print(tid, "-> error", repr(e)[:200])

asyncio.run(main(sys.argv[1]))
