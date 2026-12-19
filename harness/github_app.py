"""The harness's own identity on GitHub: a GitHub App installed on an organization.

With these three settings (in .env, never in git) the factory hosts every product repository and its issues on
GitHub, made by the App itself, not by a person:

  GITHUB_APP_ID         the App's numeric id (GitHub -> Settings -> Developer settings -> GitHub Apps -> the App)
  GITHUB_APP_KEY_PATH   path to the App's private key (.pem), kept outside the repository
  GITHUB_ORG            the organization the App is installed on; product repositories are created there

Without them the factory keeps product repositories local and attaches them as bundles (see factory.py).
The installation token lives in memory only; it is never written to a file, the ledger or a log line.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com"


class GitHubError(Exception):
    pass


def configured() -> bool:
    return all(os.environ.get(k) for k in ("GITHUB_APP_ID", "GITHUB_APP_KEY_PATH", "GITHUB_ORG"))


def _request(method: str, path: str, token: str, body: dict | None = None, kind: str = "Bearer") -> dict:
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"{kind} {token}", "Accept": "application/vnd.github+json",
                                          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "verified-delivery-harness"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise GitHubError(f"{method} {path} -> {e.code}: {e.read()[:300]!r}") from None


class App:
    """One authenticated session as the App's installation on GITHUB_ORG."""

    def __init__(self):
        import jwt                                              # PyJWT[crypto]
        self.org = os.environ["GITHUB_ORG"]
        key = Path(os.environ["GITHUB_APP_KEY_PATH"]).expanduser().read_text()
        now = int(time.time())
        app_jwt = jwt.encode({"iat": now - 60, "exp": now + 540, "iss": str(os.environ["GITHUB_APP_ID"])}, key,
                             algorithm="RS256")
        app = _request("GET", "/app", app_jwt)
        self.slug = app["slug"]
        inst = _request("GET", f"/orgs/{self.org}/installation", app_jwt)
        self.token = _request("POST", f"/app/installations/{inst['id']}/access_tokens", app_jwt)["token"]
        bot = _request("GET", f"/users/{self.slug}%5Bbot%5D", self.token)
        self.bot_name = f"{self.slug}[bot]"
        self.bot_email = f"{bot['id']}+{self.slug}[bot]@users.noreply.github.com"

    def repo_url(self, name: str) -> str:
        return f"https://github.com/{self.org}/{name}"

    def ensure_repo(self, name: str, description: str) -> str:
        try:
            _request("GET", f"/repos/{self.org}/{name}", self.token)
        except GitHubError as e:
            if "-> 404" not in str(e):
                raise
            _request("POST", f"/orgs/{self.org}/repos", self.token,
                     {"name": name, "description": description[:300], "private": False, "has_issues": True,
                      "auto_init": False})
        return self.repo_url(name)

    def open_issue(self, name: str, title: str, body: str, order_id: str) -> int:
        """One issue per order: an order that is sent twice finds its first issue again."""
        marker = f"Order: {order_id}"
        for it in _request("GET", f"/repos/{self.org}/{name}/issues?state=all&per_page=100", self.token):
            if marker in (it.get("body") or ""):
                return int(it["number"])
        return int(_request("POST", f"/repos/{self.org}/{name}/issues", self.token,
                            {"title": title[:250], "body": body})["number"])

    def comment(self, name: str, number: int, text: str) -> None:
        _request("POST", f"/repos/{self.org}/{name}/issues/{number}/comments", self.token, {"body": text})

    def push(self, repo: Path, name: str) -> None:
        """Push main without putting the token in a URL, a remote or the git config."""
        basic = base64.b64encode(f"x-access-token:{self.token}".encode()).decode()
        p = subprocess.run(["git", "-c", f"http.extraHeader=Authorization: Basic {basic}", "push", "-q",
                            self.repo_url(name) + ".git", "HEAD:refs/heads/main"],
                           cwd=repo, capture_output=True, text=True, timeout=120)
        if p.returncode != 0:
            raise GitHubError("git push failed: " + (p.stderr or "").replace(basic, "[redacted]")[:300])


if __name__ == "__main__":        # python -m harness.github_app  -> checks the setup; creates nothing, prints no secret
    if not configured():
        raise SystemExit("Set GITHUB_APP_ID, GITHUB_APP_KEY_PATH and GITHUB_ORG first (in .env, then: set -a; . ./.env; set +a)")
    a = App()
    print(f"OK: the App '{a.slug}' is installed on '{a.org}'. It will commit as {a.bot_name} <{a.bot_email}>.")
