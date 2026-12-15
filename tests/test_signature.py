"""The front door accepts both signing schemes and rejects bad, stale or unsigned calls."""
import base64, hashlib, hmac, importlib, os, time


def load(secret):
    os.environ["SIMHOURS_SECRET"] = secret
    import harness.server as s
    return importlib.reload(s).SimHoursAuth.check


def test_brief_scheme():
    check = load("sekret"); body = b'{"x":1}'; t = str(int(time.time()))
    v1 = hmac.new(b"sekret", f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    assert check({"authorization": "Bearer sekret", "x-simhours-signature": f"t={t},v1={v1}"}, body)[0]
    assert not check({"authorization": "Bearer sekret", "x-simhours-signature": f"t={t},v1={'0'*64}"}, body)[0]
    assert not check({"authorization": "Bearer wrong", "x-simhours-signature": f"t={t},v1={v1}"}, body)[0]
    old = str(int(time.time()) - 3600)
    v1o = hmac.new(b"sekret", f"{old}.".encode() + body, hashlib.sha256).hexdigest()
    assert not check({"x-simhours-signature": f"t={old},v1={v1o}"}, body)[0]


def test_standard_webhooks_scheme():
    raw = b"0123456789abcdef0123456789abcdef"; secret = "whsec_" + base64.b64encode(raw).decode()
    check = load(secret); body = b'{"y":2}'; wid, ts = "msg_1", str(int(time.time()))
    sig = base64.b64encode(hmac.new(raw, f"{wid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    assert check({"webhook-id": wid, "webhook-timestamp": ts, "webhook-signature": f"v1,{sig}"}, body)[0]
    assert not check({"webhook-id": wid, "webhook-timestamp": ts, "webhook-signature": "v1,AAAA"}, body)[0]
    assert not check({}, body)[0]


def test_setup_mode_accepts():
    assert load("")({}, b"")[0]
