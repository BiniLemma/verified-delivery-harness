"""During the hold, call ONE practice-copy tool by hand to see its real answer (factory token, practice copy only):
python -m harness.try_tool <order_id> <tool_name> '{"arg": "value"}'
Every call is appended to data/explore_<order_id>/tried.md. Undo practice changes with the practice_reset tool."""
import asyncio, json, sys
from pathlib import Path
from . import world
from .desk import kv_get

DATA = Path(__import__("os").environ.get("HARNESS_DATA") or Path(__file__).resolve().parent.parent / "data")


async def main(order_id, tool, args_json):
    w = kv_get(f"order_world:{order_id}") or {}
    if not w:
        print("No such order in this harness's data folder."); return
    args = json.loads(args_json or "{}")
    out = await world.call(w["mcp_url"], w["factory_token"], tool, args, retries=1)
    text = json.dumps(out, indent=2, default=str, ensure_ascii=False)
    print(text)
    d = DATA / f"explore_{order_id}"
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "tried.md", "a") as f:
        f.write(f"\n## {tool}  {json.dumps(args, ensure_ascii=False)}\n\n```json\n{text}\n```\n")

asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "{}"))
