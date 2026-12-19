"""Ask one follow-up question during the hold, and save the answer with the others:
python -m harness.ask <order_id> <persona_id> "<question, at most 500 characters>" """
import asyncio, sys
from . import store
from .adapter import World
from .desk import kv_get, kv_put
from .discovery import answer_text, failed
from .server import CONV


async def main(order_id, persona, question):
    w = kv_get(f"order_world:{order_id}") or {}
    fw = World(w["mcp_url"], w["factory_token"])
    await fw.load()
    answered = kv_get(f"asked:{order_id}") or {}
    key = f"{persona}|{question}"
    if key in answered and not failed(answered[key]):
        print("Already asked. Answer:\n" + answered[key]); return
    ans = answer_text(await fw.call("ask_person", persona_id=persona, person_id=persona, question=question[:500]))
    answered[key] = ans
    kv_put(f"asked:{order_id}", answered)
    pid = store.get_order(order_id)["product_id"]
    CONV.mkdir(exist_ok=True)
    with open(CONV / f"{pid}.md", "a") as f:
        f.write(f"\n## {persona} (follow-up)\n\n**Q:** {question[:500]}\n\n**A:** {ans}\n")
    print(f"Questions used so far for this order: {len(answered)} of 60\n\n{persona}: {ans}")

asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3]))
