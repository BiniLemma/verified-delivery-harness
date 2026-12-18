"""Explore a new client's world before building anything (Phase 1, factory token, practice copy).

Lesson from Halden Trail: my fake world guessed the data's shape and the guess was wrong (order lines came as a
dictionary, not a list), so every price read as $0. Here the harness looks before it builds:

1. tools.md     every world tool: name, description, inputs and which inputs are required;
2. policies.md  every policy page, read in full;
3. samples.md   a real answer from every READ-ONLY practice tool, called with ids found in earlier answers.

Nothing here changes the practice copy: a tool is only called when its name reads like a read and not a write.
Everything is written to data/explore_<order_id>/.
"""
import asyncio, json, re
from pathlib import Path
from . import world

READ_WORDS = ("get", "list", "search", "find", "read", "view", "lookup", "show", "history", "schedule", "status")
WRITE_WORDS = ("create", "update", "set", "add", "remove", "delete", "cancel", "pause", "resume", "skip", "swap",
               "refund", "credit", "reply", "post", "send", "submit", "approve", "request", "mark", "change",
               "reset", "note", "assign", "close", "issue", "charge", "move", "write", "report_change", "ask")
SKIP = {"view", "ask_person", "world_ask", "practice_reset", "mark_build_complete", "report_change_live"}
MAX_CALLS = 70
CALL_TIMEOUT_S = 20


def is_read_tool(name: str) -> bool:
    n = name.lower()
    if n in SKIP:
        return False
    words = re.split(r"[_\-.]+", n)           # whole words, so "address" is not "add"
    return any(w in READ_WORDS for w in words) and not any(w in WRITE_WORDS for w in words)


def _schema(tool: dict) -> tuple[dict, list]:
    s = tool.get("input_schema") or {}
    return s.get("properties") or {}, list(s.get("required") or [])


def collect_values(obj, found: dict, depth: int = 0):
    """Walk an answer and remember example values for every id-like, email-like and date-like field."""
    if depth > 6:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            if isinstance(v, (str, int)) and not isinstance(v, bool):
                if kl == "id" or kl.endswith("_id") or kl.endswith("id") or "email" in kl or "date" in kl \
                        or kl in ("day", "week", "sku", "code", "slug", "page"):
                    lst = found.setdefault(kl, [])
                    if v not in lst and len(lst) < 4:
                        lst.append(v)
            collect_values(v, found, depth + 1)
    elif isinstance(obj, list):
        for v in obj[:10]:
            collect_values(v, found, depth + 1)


PREFIX_ID = {"helpdesk": "ticket_id", "orders": "order_id", "order": "order_id", "subscription": "subscription_id",
             "payments": "order_id", "kitchen": "date", "policy": "page_id", "teamchat": "channel"}


def args_for(tool_name: str, props: dict, required: list, found: dict) -> dict | None:
    """Fill each required input from values seen so far; None when a required input has no candidate."""
    args = {}
    prefix = tool_name.split("_")[0].lower()
    for p in required:
        pl = p.lower()
        cands = found.get(pl)
        if not cands and pl == "id":
            cands = found.get(PREFIX_ID.get(prefix, ""), []) or found.get("id")
        if not cands and ("query" in pl or pl == "q"):
            cands = [""]
        if not cands and ("date" in pl or "day" in pl):
            cands = found.get("date") or found.get("delivery_date") or found.get("day")
        if not cands:
            for k, v in found.items():               # e.g. "customer" accepts a customer_id we saw
                if k.startswith(pl) or pl.startswith(k.replace("_id", "")):
                    cands = v
                    break
        if not cands:
            return None
        typ = (props.get(p) or {}).get("type")
        val = cands[0]
        if typ == "integer":
            try:
                val = int(val)
            except (TypeError, ValueError):
                return None
        args[p] = val
    return args


async def _call(url, token, tool, args):
    try:
        return await asyncio.wait_for(world.call(url, token, tool, args, retries=1), CALL_TIMEOUT_S)
    except Exception as e:
        return {"is_error": True, "text": f"explore call failed: {e!r}"}


def _short(out, n=3000) -> str:
    t = json.dumps(out, indent=2, default=str, ensure_ascii=False)
    return t if len(t) <= n else t[:n] + f"\n... ({len(t) - n} more characters in samples.json)"


async def explore(order_id: str, url: str, token: str, tools: dict, data_dir: Path, seed=None) -> Path:
    """seed: anything already read (the brief from `view`), so ids it mentions can be tried too."""
    out_dir = data_dir / f"explore_{order_id}"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. tools.md
    lines = [f"# World tools ({len(tools)})\n"]
    for name in sorted(tools):
        props, req = _schema(tools[name])
        kind = "read" if is_read_tool(name) else ("—" if name in SKIP else "write")
        lines.append(f"## {name}  ({kind})\n\n{(tools[name].get('description') or '').strip()}\n")
        for p, d in props.items():
            star = " **(required)**" if p in req else ""
            lines.append(f"- `{p}`: {d.get('type', '')}{star} {d.get('description', '') or ''}".rstrip())
        lines.append("")
    (out_dir / "tools.md").write_text("\n".join(lines))

    calls, samples, found = 0, [], {}
    if seed is not None:
        collect_values(seed, found)

    # 2. policies.md: every page, in full
    pol_lines = ["# Policy pages\n"]
    lister = next((n for n in tools if n.startswith("policy") and ("list" in n or "index" in n or "search" in n)), None)
    reader = next((n for n in tools if n.startswith("policy") and any(w in n for w in ("read", "get", "page", "show"))
                   and n != lister), None)
    if lister:
        props, req = _schema(tools[lister])
        listed = await _call(url, token, lister, {p: "" for p in req})
        calls += 1
        samples.append({"tool": lister, "args": {}, "out": listed})
        pol_lines.append(f"## {lister}\n\n```json\n{_short(listed, 6000)}\n```\n")
        ids = []
        items = listed if isinstance(listed, list) else next(
            (listed[k] for k in ("pages", "policies", "items", "results", "data") if isinstance(listed, dict)
             and isinstance(listed.get(k), list)), [])
        for it in items:
            if isinstance(it, dict):
                ids.append(it.get("id") or it.get("page_id") or it.get("slug") or it.get("name"))
            elif isinstance(it, str):
                ids.append(it)
        if reader:
            rprops, rreq = _schema(tools[reader])
            key = (rreq or list(rprops) or ["id"])[0]
            for pid in [i for i in ids if i][:30]:
                page = await _call(url, token, reader, {key: pid})
                calls += 1
                samples.append({"tool": reader, "args": {key: pid}, "out": page})
                text = page.get("text") or page.get("body") or page.get("content") or page.get("markdown") \
                    if isinstance(page, dict) else None
                pol_lines.append(f"## {pid}\n\n" + (text if isinstance(text, str) else f"```json\n{_short(page, 8000)}\n```") + "\n")
    else:
        pol_lines.append("No policy list tool found.")
    (out_dir / "policies.md").write_text("\n".join(pol_lines))
    for s in samples:
        collect_values(s["out"], found)

    # 3. samples.md: read tools without required inputs first, then the rest with ids we have seen
    reads = [n for n in sorted(tools) if is_read_tool(n) and n not in (lister, reader)]
    no_args = [n for n in reads if not _schema(tools[n])[1]]
    with_args = [n for n in reads if _schema(tools[n])[1]]
    for name in no_args:
        if calls >= MAX_CALLS:
            break
        o = await _call(url, token, name, {})
        calls += 1
        samples.append({"tool": name, "args": {}, "out": o})
        collect_values(o, found)
    for _round in range(2):                      # a second round can use ids found in the first
        for name in with_args:
            if calls >= MAX_CALLS:
                break
            if any(s["tool"] == name and not (isinstance(s["out"], dict) and s["out"].get("is_error")) for s in samples):
                continue
            props, req = _schema(tools[name])
            a = args_for(name, props, req, found)
            if a is None:
                continue
            o = await _call(url, token, name, a)
            calls += 1
            samples.append({"tool": name, "args": a, "out": o})
            collect_values(o, found)

    (out_dir / "samples.json").write_text(json.dumps(samples, indent=2, default=str, ensure_ascii=False))
    md = [f"# Real answers from the practice copy ({len(samples)} calls)\n",
          "Ids seen: " + ", ".join(f"{k}={v[:2]}" for k, v in sorted(found.items())) + "\n"]
    for s in samples:
        md.append(f"## {s['tool']}  {json.dumps(s['args'], default=str, ensure_ascii=False)}\n\n```json\n{_short(s['out'])}\n```\n")
    not_called = [n for n in with_args if not any(s["tool"] == n for s in samples)]
    if not_called:
        md.append("## Read tools not called (no value for a required input)\n\n" + "\n".join(f"- {n}" for n in not_called))
    (out_dir / "samples.md").write_text("\n".join(md))
    return out_dir
