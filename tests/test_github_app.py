"""Hosting through the GitHub App: repository, issue and commit under the App's bot; any failure falls back to local."""
import subprocess
from harness import factory, github_app, server, store
from harness.desk import kv_get


class FakeApp:
    def __init__(self):
        self.org, self.bot_name, self.bot_email = "acme-factory", "vdh-factory[bot]", "1+vdh-factory[bot]@users.noreply.github.com"
        self.issues, self.pushed, self.comments = [], [], []

    def repo_url(self, n): return f"https://github.com/{self.org}/{n}"
    def ensure_repo(self, n, d): return self.repo_url(n)
    def open_issue(self, n, t, b, o): self.issues.append(o); return 7
    def push(self, repo, n): self.pushed.append(n)
    def comment(self, n, num, text): self.comments.append((num, text))


def test_hosted_repo_issue_and_bot_commit(monkeypatch):
    app = FakeApp()
    monkeypatch.setattr(github_app, "configured", lambda: True)
    monkeypatch.setattr(github_app, "App", lambda: app)
    monkeypatch.setattr(factory, "IDENTITY", dict(factory.IDENTITY))
    store.put_order("o-gh", {"order_id": "o-gh", "run_id": "run-gh", "kind": "new_product", "client_name": "Larkspur Pantry",
                             "request_text": "Build it.", "virtual_now": "2026-03-08T18:00:00Z", "product_id": "p-gh"}, "p-gh")
    sha = server.build_version("o-gh", "1.0.0")
    repo = factory.WORKSPACE / "p-gh" / "repo"
    log = subprocess.check_output(["git", "log", "-1", "--format=%an|%ae|%B"], cwd=repo, text=True)
    assert log.startswith("vdh-factory[bot]|1+vdh-factory[bot]@") and "Issue: acme-factory/p-gh#7" in log
    assert app.pushed == ["p-gh"] and app.comments[0][0] == 7 and sha in app.comments[0][1]
    assert kv_get("repo_url:p-gh") == "https://github.com/acme-factory/p-gh"
    assert (repo / "issues" / "007.md").exists()


def test_github_failure_falls_back_to_local(monkeypatch):
    def boom():
        raise github_app.GitHubError("GET /app -> 401")
    monkeypatch.setattr(github_app, "configured", lambda: True)
    monkeypatch.setattr(github_app, "App", boom)
    store.put_order("o-gh2", {"order_id": "o-gh2", "run_id": "run-gh", "kind": "new_product", "client_name": "Larkspur Pantry",
                              "request_text": "Build it.", "virtual_now": "2026-03-08T18:00:00Z", "product_id": "p-gh2"}, "p-gh2")
    server.build_version("o-gh2", "1.0.0")
    assert kv_get("repo_url:p-gh2") == server.REPO_URL
    import json
    last = [json.loads(l) for l in (factory.LEDGER / "p-gh2.jsonl").read_text().splitlines()]
    impl = next(l for l in last if l["stage"] == "implement")
    assert "kept local" in impl["note"] and "401" in impl["note"]
