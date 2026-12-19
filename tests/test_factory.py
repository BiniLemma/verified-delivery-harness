"""The factory: a product repository per client, an issue per order, a mold with provenance, the gate, the ledger."""
import json, subprocess
from pathlib import Path
from harness import factory, store, server
from harness.desk import kv_put, kv_get

ANSWERS = {
    "aoife|Which refunds need approval before money moves?": "Anything of 300 euro or more needs my approval in #accounts first.",
    "declan|When does each box close for changes?": "Tuesday boxes close Sunday 18:00. Thursday ones close Tuesday 18:00.",
    "roisin|How should replies read?": "Short and warm. Sign them The Larkspur Pantry team.",
}


def order(oid, kind, text, now):
    return {"order_id": oid, "run_id": "run-test-1", "kind": kind, "client_name": "Larkspur Pantry",
            "request_text": text, "virtual_now": now, "product_id": "p-test-fac"}


def test_build_commit_issue_mold_gate_and_ledger():
    store.put_order("o-new", order("o-new", "new_product", "Build a box desk.", "2026-03-08T18:00:00Z"), "p-test-fac")
    kv_put("asked:o-new", ANSWERS)
    sha1 = server.build_version("o-new", "1.0.0")
    store.put_order("o-chg", order("o-chg", "change", "Refunds over EUR 20 need Aoife.", "2026-03-10T13:00:00Z"), "p-test-fac")
    sha2 = server.build_version("o-chg", "1.1.0")

    repo = factory.WORKSPACE / "p-test-fac" / "repo"
    log = subprocess.check_output(["git", "log", "--format=%an|%H|%B"], cwd=repo, text=True)
    assert log.count("verified-delivery-harness[bot]|") == 3            # create + 1.0.0 + 1.1.0
    assert "Issue: #1" in log and "Issue: #2" in log and "Order: o-chg" in log and "Run: run-test-1" in log
    assert sha1 != sha2 and sha2 in log
    assert (repo / "issues" / "002.md").read_text().count("Refunds over EUR 20 need Aoife.") == 1
    assert not (repo / "tests").exists() and not (repo / "checks").exists()   # checks are held out

    mold = json.loads((factory.MOLDS / "p-test-fac" / "1.0.0.json").read_text())
    assert mold["values"]["approval_minor"] == 30000
    assert mold["provenance"]["approval_minor"]["person"] == "aoife"
    assert "300" in mold["provenance"]["approval_minor"]["quote"]
    assert mold["provenance"]["office_channel"]["source"] == "default"      # nobody in this test named it
    assert kv_get("mold:p-test-fac:1.1.0")["missing_over_minor"] == 2000

    lines = [json.loads(l) for l in (factory.LEDGER / "p-test-fac.jsonl").read_text().splitlines()]
    stages = [(l["stage"], l["outcome"]) for l in lines]
    assert stages == [("mold", "ok"), ("implement", "ok"), ("evaluate", "passed")] * 2
    assert all(l["route"] == "plain code" and l["tokens_in"] == 0 for l in lines)   # no gateway offered here
    assert lines[1]["commit"] == sha1 and lines[4]["commit"] == sha2

    rows = factory.GATE_CSV.read_text().splitlines()
    assert len(rows) == 3 and rows[1].endswith(",True,pass") and "1.1.0" in rows[2]
    assert (factory.PRODUCTS / "p-test-fac" / "p-test-fac.bundle").exists()
    assert "Issue: #2" in (factory.PRODUCTS / "p-test-fac" / "commits.txt").read_text()


def test_gateway_is_read_from_any_shape_and_never_logged(tmp_path, monkeypatch):
    gw = factory.Gateway.from_order({"openai": {"base_url": "https://gw.example/v1", "api_key": "sk-x"}, "model": "m1"})
    assert (gw.base_url, gw.key, gw.model) == ("https://gw.example/v1", "sk-x", "m1")
    assert factory.Gateway.from_order(None) is None
    monkeypatch.setattr(factory, "LEDGER", tmp_path)
    factory.write_ledger({"product_id": "p", "stage": "x", "api_key": "sk-x", "nested": {"token": "t"}})
    text = (tmp_path / "p.jsonl").read_text()
    assert "sk-x" not in text and '"t"' not in text
