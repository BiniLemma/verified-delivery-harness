"""Client for the Sim Hours world's MCP server (world.mcp_url), with a factory or app token."""
import asyncio, json
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def _with_session(url: str, token: str, fn):
    async with streamablehttp_client(url, headers={"Authorization": f"Bearer {token}"}) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            return await fn(s)


def unwrap(out):
    """Sim Hours wraps every answer: {ok, data: {status, replayed, response, tool}, error, grade}.
    Returns the response itself, or {"is_error": True, "error": <code>, "text": <message>} when ok is false."""
    if isinstance(out, dict) and "ok" in out and ("data" in out or "error" in out):
        if out.get("ok") is False:
            err = out.get("error") or {}
            code = err.get("code", "error") if isinstance(err, dict) else str(err)
            msg = err.get("message", "") if isinstance(err, dict) else ""
            return {"is_error": True, "error": code, "text": f"{code}: {msg}"}
        data = out.get("data")
        if isinstance(data, dict) and "response" in data:
            return data["response"]
        return data
    return out


def _result_to_py(res):
    if getattr(res, "structuredContent", None):
        return unwrap(res.structuredContent)
    texts = [c.text for c in res.content if getattr(c, "type", "") == "text"]
    joined = "\n".join(texts)
    try:
        return unwrap(json.loads(joined))
    except Exception:
        return {"text": joined, "is_error": bool(getattr(res, "isError", False))}


async def list_tools(url: str, token: str):
    async def fn(s):
        t = await s.list_tools()
        return [{"name": x.name, "description": x.description, "input_schema": x.inputSchema} for x in t.tools]
    return await _with_session(url, token, fn)


async def call(url: str, token: str, tool: str, args: dict, retries: int = 3):
    """Call one world tool. Retries on errors that look temporary (for example a 503)."""
    last = None
    for attempt in range(retries + 1):
        try:
            async def fn(s):
                return _result_to_py(await s.call_tool(tool, args))
            out = await _with_session(url, token, fn)
            text = json.dumps(out, default=str)
            if isinstance(out, dict) and out.get("is_error") and ("503" in text or "unavailable" in text.lower()) and attempt < retries:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            return out
        except Exception as e:  # network or protocol error
            last = e
            if attempt < retries:
                await asyncio.sleep(1.5 * (attempt + 1))
    return {"is_error": True, "text": f"call failed: {last!r}"}
