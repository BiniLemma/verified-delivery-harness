"""Calls world tools by meaning, not by exact argument names.

The world publishes each tool's input schema. smart_call() reads it and fills each argument from the values
we have, by name or by a known alias, so a tool that calls its argument `ticket` or `ticket_id` both work.
Every call and its answer is logged, so a wrong guess shows up at once in data/.
"""
import json
from . import store, world

ALIASES = {
    "ticket_id": ["ticket_id", "ticket", "id", "ticketId"],
    "order_id": ["order_id", "order", "order_number", "orderId", "order_no"],
    "email": ["email", "customer_email", "customer", "customerEmail"],
    "line_id": ["line_id", "line", "item_id", "sku", "lineId", "item"],
    "amount": ["amount", "amount_usd", "value", "total"],
    "idempotency_key": ["idempotency_key", "idempotencyKey", "key"],
    "text": ["text", "body", "message", "reply", "content", "note"],
    "status": ["status", "state"],
    "days": ["days", "window_days", "lookback_days", "last_days", "n"],
    "channel": ["channel", "room"],
    "summary": ["summary", "reason", "description", "title"],
    "free": ["free", "free_label", "prepaid", "waive_fee"],
    "person_id": ["person_id", "person", "who"],
    "question": ["question", "q", "text"],
    "reason": ["reason", "why"],
    "query": ["query", "q", "search"],
}


class World:
    def __init__(self, url: str, token: str):
        self.url, self.token, self.tools = url, token, {}

    async def load(self):
        self.tools = {t["name"]: t for t in await world.list_tools(self.url, self.token)}
        return self.tools

    def find(self, name: str):
        if name in self.tools:
            return name
        for n in self.tools:
            if n.endswith(name) or name.endswith(n):
                return n
        return name

    def build_args(self, tool: str, values: dict) -> dict:
        schema = (self.tools.get(tool) or {}).get("input_schema") or {}
        props = schema.get("properties") or {}
        if not props:
            return {k: v for k, v in values.items() if v is not None}
        args = {}
        for prop in props:
            if prop in values and values[prop] is not None:
                args[prop] = values[prop]
                continue
            for canon, names in ALIASES.items():
                if prop in names and canon in values and values[canon] is not None:
                    args[prop] = values[canon]
                    break
        return args

    async def call(self, name: str, **values):
        tool = self.find(name)
        args = self.build_args(tool, values)
        out = await world.call(self.url, self.token, tool, args)
        store.log_event("world_call", {"tool": tool, "args": args, "out": out})
        return out


def is_error(out) -> bool:
    if not isinstance(out, dict):
        return False
    if out.get("is_error") or out.get("error"):
        return True
    return str(out.get("ok", "")).lower() == "false"


def text_of(out) -> str:
    return json.dumps(out, default=str).lower()
