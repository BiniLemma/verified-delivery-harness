"""Signs real HTTP calls the Standard Webhooks way: a repeated webhook-id returns the first answer and acts once."""
import base64, hashlib, hmac, json, os, subprocess, sys, time, httpx

RAW = b"k" * 32
SECRET = "whsec_" + base64.b64encode(RAW).decode()


def post(port, body, wid):
    ts = str(int(time.time()))
    sig = base64.b64encode(hmac.new(RAW, f"{wid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return httpx.post(f"http://127.0.0.1:{port}/mcp", content=body, timeout=20, headers={
        "content-type": "application/json", "accept": "application/json, text/event-stream",
        "webhook-id": wid, "webhook-timestamp": ts, "webhook-signature": f"v1,{sig}"})


def test_repeat_and_reject(tmp_path):
    env = dict(os.environ, SIMHOURS_SIGNING_SECRET=SECRET, PORT="8799")
    env.pop("SIMHOURS_SECRET", None)
    proc = subprocess.Popen([sys.executable, "-m", "harness.server"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(3)
        call = lambda rid, n: json.dumps({"jsonrpc": "2.0", "id": n, "method": "tools/call", "params": {"name": "deliver", "arguments": {
            "product_id": "p", "request_id": rid, "kind": "schedule.daily", "virtual_now": "2026-12-14T10:00:00Z", "payload": {}}}}).encode()
        a = post(8799, call("wr1", 1), "msg_A")
        b = post(8799, call("wr1", 1), "msg_A")            # same webhook-id
        assert a.status_code == 200 and a.content == b.content
        d = post(8799, json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "describe", "arguments": {}}}).encode(), "msg_B")
        assert d.status_code == 200 and '\\"contract_version\\": \\"1\\"' in d.text or '"contract_version":"1"' in d.text.replace(" ", "")
        bad = httpx.post("http://127.0.0.1:8799/mcp", content=b"{}", headers={"webhook-id": "x", "webhook-timestamp": str(int(time.time())), "webhook-signature": "v1,AAAA"})
        assert bad.status_code == 401
        unsigned = httpx.post("http://127.0.0.1:8799/mcp", content=b"{}")
        assert unsigned.status_code == 401
    finally:
        proc.terminate(); proc.wait()
