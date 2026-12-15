"""Run discovery again for a held order (questions already answered are not asked again), then hold:
python -m harness.rediscover <order_id>"""
import asyncio, os, sys
os.environ["HOLD_BUILD"] = "1"
from .server import handle_order
from . import store

asyncio.run(handle_order(sys.argv[1]))
o = store.get_order(sys.argv[1])
print("order:", o["state"], "|", o["stage"], "|", o["note"])
