"""Answers the contract check compares: a repeated order answers identically; order_status never sends null."""
import importlib, os


def test_repeated_order_identical_and_status_shape(tmp_path):
    os.environ["SIMHOURS_SECRET"] = "x"
    import harness.server as s
    s = importlib.reload(s)
    s.run_in_background = lambda *a, **k: None          # no world here; only the answers matter
    args = dict(order_id="cc-1", run_id="r", kind="new_product", client_name="C", request_text="t",
                world={"mcp_url": "http://127.0.0.1:9/mcp", "factory_token": "f", "app_token": "a", "expires_at": "z"},
                virtual_now="2026-12-14T09:00:00Z")
    assert s.submit_order(**args) == s.submit_order(**args)
    st = s.order_status("cc-1")
    assert st["state"] in {"queued", "discovering", "building", "testing", "deploying", "live", "failed"}
    assert "release" not in st and all(v is not None for v in st.values())
    assert "release" not in s.order_status("nope")
