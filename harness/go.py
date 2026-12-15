"""Release a held order and start the shift:  python -m harness.go <order_id>"""
import asyncio, json, sys
from .server import finish_build

out = asyncio.run(finish_build(sys.argv[1]))
print("mark_build_complete answered:", json.dumps(out, default=str)[:500])
