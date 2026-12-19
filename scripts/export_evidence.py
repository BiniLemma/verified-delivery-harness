"""Export a run's evidence from a harness data folder into the repository, with no tokens or secrets.

    python scripts/export_evidence.py <data-folder> <label> <run_id>

Writes
  deliveries/<label>.csv       one row per delivery: request id, kind, ticket/order, simulated time,
                                status, rules version that served it, the desk's summary, real arrival time
  ledger/events-<label>.csv    the run's order, release, change and approval events, in time order

Only these fields are read; world tokens, signing secrets and webhook bodies are never written.
"""
import csv, json, sqlite3, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET_WORDS = ("token", "secret", "authorization", "bearer", "whsec", "password")


def utc(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean(obj):
    if isinstance(obj, dict):
        return {k: ("[redacted]" if any(w in k.lower() for w in SECRET_WORDS) else clean(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean(v) for v in obj]
    if isinstance(obj, str) and any(w in obj.lower() for w in ("whsec_", "bearer ")):
        return "[redacted]"
    return obj


def main(data_dir: str, label: str, run_id: str):
    db = sqlite3.connect(Path(data_dir) / "harness.db")
    vnow = {}
    for (body,) in db.execute("SELECT body FROM events WHERE kind='deliver' ORDER BY id"):
        b = json.loads(body)
        vnow.setdefault(b.get("request_id"), b.get("virtual_now", ""))

    (ROOT / "deliveries").mkdir(exist_ok=True)
    rows = db.execute("SELECT request_id, kind, payload, result, served_by, at FROM deliveries ORDER BY at").fetchall()
    with open(ROOT / "deliveries" / f"{label}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["run_id", "request_id", "kind", "ticket_id", "order_id", "virtual_now", "status",
                    "served_by_version", "summary", "received_utc"])
        for rid, kind, payload, result, served, at in rows:
            p = clean(json.loads(payload or "{}"))
            r = clean(json.loads(result or "{}"))
            w.writerow([run_id, rid, kind, p.get("ticket_id", p.get("job", "")), p.get("order_id", ""),
                        vnow.get(rid, ""), r.get("status", ""), r.get("served_by_version") or served or "",
                        str(r.get("summary", ""))[:300], utc(at)])

    (ROOT / "ledger").mkdir(exist_ok=True)
    keep = ("submit_order", "build_complete", "change_live", "order_error", "webhook_approval", "model_gateway",
            "gate", "held_for_change", "factory_error")
    with open(ROOT / "ledger" / f"events-{label}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["run_id", "utc", "event", "order_id", "detail"])
        for at, kind, body in db.execute("SELECT at, kind, body FROM events ORDER BY id"):
            b = json.loads(body)
            if kind == "world_call":
                tool = b.get("tool")
                if tool not in ("mark_build_complete", "report_change_live", "teamchat_request_approval",
                                "teamchat_get_approval", "kitchen_file_packing_report"):
                    continue
                detail = {"tool": tool, "args": clean(b.get("args")), "out": clean(b.get("out"))}
                w.writerow([run_id, utc(at), "world_call:" + tool, (b.get("args") or {}).get("order_id", ""),
                            json.dumps(detail, ensure_ascii=False)[:600]])
            elif kind in keep:
                b = clean(b)
                if kind == "submit_order":
                    if b.get("run_id") != run_id:          # test entries written before tests were isolated
                        continue
                    b = {k: b.get(k) for k in ("order_id", "kind", "client_name", "virtual_now", "product_id", "request_text")}
                w.writerow([run_id, utc(at), kind, b.get("order_id", ""), json.dumps(b, ensure_ascii=False)[:600]])
    print(f"{label}: {len(rows)} deliveries")


if __name__ == "__main__":
    main(*sys.argv[1:4])
