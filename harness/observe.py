"""Learning-run mode (OBSERVE_ONLY=1): take every delivery, read what it refers to with READ-ONLY tools, save it,
and change nothing in the live world. Used for one run to see the real tickets, the packing-report job and the
change order before the desk for a new client is written."""
import json
from pathlib import Path
from . import world
from .explore import is_read_tool, collect_values, args_for
from .desk import kv_get

DATA = Path(__import__("os").environ.get("HARNESS_DATA") or Path(__file__).resolve().parent.parent / "data")


async def observe(product_id: str, request_id: str, kind: str, payload: dict | None, virtual_now: str) -> dict:
    out_dir = DATA / "observed"
    out_dir.mkdir(parents=True, exist_ok=True)
    w = kv_get(f"world:{product_id}") or {}
    tools = {}
    for f in sorted(DATA.glob("world_tools_*.json")):
        for t in json.loads(f.read_text()):
            tools[t["name"]] = t
    found = {}
    collect_values(payload or {}, found)
    reads = []
    for name in sorted(tools):
        if not is_read_tool(name):
            continue
        s = tools[name].get("input_schema") or {}
        req = list(s.get("required") or [])
        if not req or len(reads) >= 8:
            continue
        a = args_for(name, s.get("properties") or {}, req, found)
        if a is None:
            continue
        try:
            o = await world.call(w["url"], w["app_token"], name, a, retries=1, timeout=12)
        except Exception as e:
            o = {"is_error": True, "text": repr(e)}
        reads.append({"tool": name, "args": a, "out": o})
        collect_values(o, found)
    rec = {"request_id": request_id, "kind": kind, "virtual_now": virtual_now, "payload": payload, "reads": reads}
    (out_dir / f"{virtual_now.replace(':', '')}_{request_id}.json").write_text(
        json.dumps(rec, indent=2, default=str, ensure_ascii=False))
    return {"status": "rejected", "summary": "learning run: request observed and saved; no action taken"}
