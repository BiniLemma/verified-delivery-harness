"""The factory side of the harness: each client gets its own product repository, an issue per order, a mold with
provenance, a held-out gate before every release, and a ledger line for every stage.

  product repository   var/workspace/<product_id>/repo   (git, every commit by verified-delivery-harness[bot])
  attached copy        products/<product_id>/            (git bundle, commit log, issue files)
  molds                molds/<product_id>/<version>.json (each value with where it came from)
  ledger               ledger/stages/<product_id>.jsonl  (stage, routing, tokens, cost, time, outcome, commit)
  gate records         gate/release-gate.csv             (two runs of the held-out checks per release)

Money and customer decisions stay in plain code (harness/larkspur.py). The only stage that may use a model is the
quote check in the mold stage, and only through the Sim Hours model gateway when an order offers one.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = Path(os.environ.get("HARNESS_WORKSPACE") or ROOT / "var" / "workspace")
PRODUCTS = Path(os.environ.get("HARNESS_PRODUCTS") or ROOT / "products")
MOLDS = Path(os.environ.get("HARNESS_MOLDS") or ROOT / "molds")
LEDGER = Path(os.environ.get("HARNESS_LEDGER") or ROOT / "ledger" / "stages")
GATE_CSV = Path(os.environ.get("HARNESS_GATE_CSV") or ROOT / "gate" / "release-gate.csv")
EXAMINER = ROOT / "checks" / "examiner.json"

BOT_NAME = "verified-delivery-harness[bot]"
BOT_EMAIL = "verified-delivery-harness-bot@users.noreply.github.com"
HARNESS = "verified-delivery-harness"
# the code a Larkspur product is built from (copied into the product repository at each version)
TEMPLATE_FILES = ["harness/larkspur.py", "harness/normalize.py", "harness/world.py", "harness/store.py"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def harness_commit() -> str:
    sha = os.environ.get("HARNESS_COMMIT")
    if sha:
        return sha
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "0000000"


# ------------------------------------------------------------------ routing
# Which way each stage goes, and why. Every ledger line records the route it actually took.
ROUTES = {
    "discover":   ("plain code", "questions come from a fixed plan per topic owner; a model adds cost and no facts"),
    "mold":       ("plain code; model gateway only for the yes/no quote check, when the order offers one",
                   "rule values decide money, so code sets them; reading whether a sentence states a rule is the "
                   "one step where a small model can help, and it never changes a value"),
    "implement":  ("plain code", "the desk is copied from a tested template; no generated code reaches a client"),
    "evaluate":   ("plain code (pytest, twice)", "a check must give the same answer every time"),
    "release":    ("plain code", "one contract call"),
    "deliver":    ("plain code, two lanes: complaints, approvals and scheduled jobs in the priority lane; bulk box "
                   "changes (LR-/LM-/LW- tickets) in the bulk lane, at most 2 world calls in flight and never the "
                   "last 2 slots", "graded complaints lost their world-call slots to bulk changes in runs 3 and 4; "
                   "every live decision moves money or changes a box, so it stays in exact code"),
}

# ------------------------------------------------------------------ ledger
SECRET_KEYS = re.compile(r"(token|secret|password|api_key|apikey|authorization)$", re.I)


def _clean(obj):
    if isinstance(obj, dict):
        return {k: ("[redacted]" if SECRET_KEYS.search(str(k)) else _clean(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_clean(v) for v in obj]
    return obj


class Stage:
    """Time one stage and write one ledger line for it.

        with Stage("mold", pid, order, run) as st:
            ...; st.note = "..."; st.commit = sha; st.route("gateway", "gpt-x", tokens_in, tokens_out, cost)
    """

    def __init__(self, stage: str, product_id: str, order_id: str, run_id: str):
        self.rec = {"stage": stage, "product_id": product_id, "order_id": order_id, "run_id": run_id,
                    "harness": HARNESS, "route": "plain code", "model": None, "tokens_in": 0, "tokens_out": 0,
                    "cost_usd": 0.0, "commit": None, "harness_commit": harness_commit(), "outcome": "ok", "note": ""}
        self.extra: dict = {}

    def route(self, route: str, model: str | None, tokens_in: int = 0, tokens_out: int = 0, cost_usd: float = 0.0):
        self.rec.update(route=route, model=model)
        self.rec["tokens_in"] += int(tokens_in or 0)
        self.rec["tokens_out"] += int(tokens_out or 0)
        self.rec["cost_usd"] = round(self.rec["cost_usd"] + float(cost_usd or 0), 6)

    def __enter__(self):
        self.rec["started_at"] = now_iso()
        self._t = time.monotonic()
        return self

    def __exit__(self, et, ev, tb):
        self.rec["duration_s"] = round(time.monotonic() - self._t, 3)
        if et is not None:
            self.rec["outcome"] = "error"
            self.rec["note"] = (self.rec["note"] + f" {et.__name__}: {ev}")[:500]
        write_ledger(self.rec | self.extra)
        return False

    def __setattr__(self, name, value):
        if name in ("note", "commit", "outcome"):
            self.rec[name] = value
        else:
            object.__setattr__(self, name, value)


def write_ledger(rec: dict) -> None:
    LEDGER.mkdir(parents=True, exist_ok=True)
    rec = {"recorded_at": now_iso()} | _clean(rec)
    with open(LEDGER / f"{rec['product_id']}.jsonl", "a") as f:
        f.write(json.dumps(rec, default=str) + "\n")


# ------------------------------------------------------------------ product repository
IDENTITY = {"name": BOT_NAME, "email": BOT_EMAIL}     # replaced by the GitHub App's bot when one is configured


def _git(repo: Path, *args: str) -> str:
    n, e = IDENTITY["name"], IDENTITY["email"]
    env = os.environ | {"TZ": "UTC", "GIT_AUTHOR_NAME": n, "GIT_AUTHOR_EMAIL": e,
                        "GIT_COMMITTER_NAME": n, "GIT_COMMITTER_EMAIL": e}
    return subprocess.check_output(["git", *args], cwd=repo, text=True, env=env, stderr=subprocess.STDOUT).strip()


def ensure_repo(product_id: str, client_name: str) -> Path:
    """Create the product's own repository on first use. Nothing from the harness repository's history goes in."""
    repo = WORKSPACE / product_id / "repo"
    if (repo / ".git").exists():
        return repo
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / "README.md").write_text(
        f"# {client_name} desk ({product_id})\n\nBuilt and maintained by {IDENTITY['name']} from the harness "
        f"`{HARNESS}`. Each version is one commit that names its issue, run and order.\n"
        "The held-out checks are not in this repository.\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"Create the {client_name} product repository")
    return repo


def issue_text(order: dict) -> tuple[str, str]:
    title = f"{order['kind']} for {order['client_name']} ({order['order_id']})"
    body = (f"Order: {order['order_id']}\nRun: {order['run_id']}\nOpened (simulated time): {order['virtual_now']}\n"
            f"Opened by: {IDENTITY['name']}\n\n## Request, word for word\n\n> {order['request_text']}\n")
    return title, body


def open_issue(repo: Path, order: dict, number: int | None = None) -> int:
    """One issue per order, kept as a file in the product repository (issues/NNN.md). When the product is hosted,
    `number` is the GitHub issue's number and the file mirrors it."""
    issues = repo / "issues"
    issues.mkdir(exist_ok=True)
    for f in sorted(issues.glob("*.md")):                       # the same order never opens a second issue
        if f"Order: {order['order_id']}\n" in f.read_text():
            return int(f.stem)
    n = number or len(list(issues.glob("*.md"))) + 1
    title, body = issue_text(order)
    (issues / f"{n:03d}.md").write_text(f"# Issue #{n}: {title}\n\n{body}")
    return n


def file_hashes(paths: list[Path]) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def implement(repo: Path, version: str, mold: dict, issue: int, order: dict, issue_ref: str | None = None) -> str:
    """Write this version into the product repository and commit it as the bot. Returns the commit sha."""
    desk = repo / "desk"
    desk.mkdir(exist_ok=True)
    for rel in TEMPLATE_FILES:
        shutil.copy2(ROOT / rel, desk / Path(rel).name)
    (repo / "mold").mkdir(exist_ok=True)
    (repo / "mold" / f"{version}.json").write_text(json.dumps(mold, indent=2, ensure_ascii=False))
    (repo / "VERSION").write_text(version + "\n")
    _git(repo, "add", "-A")
    msg = (f"Build the {order['client_name']} desk from the mold (v{version})\n\n"
           f"Issue: {issue_ref or f'#{issue}'}\nRun: {order['run_id']}\nOrder: {order['order_id']}\n"
           f"Harness-Commit: {harness_commit()}\n")
    try:
        _git(repo, "commit", "-q", "-m", msg)
    except subprocess.CalledProcessError as e:       # nothing changed (a repeated order): reuse the last commit
        if "nothing to commit" not in (e.output or ""):
            raise
    return _git(repo, "rev-parse", "HEAD")


def export_product(product_id: str) -> Path:
    """Attach the product repository to the harness repository: a git bundle, its commit log and its issues."""
    repo = WORKSPACE / product_id / "repo"
    out = PRODUCTS / product_id
    out.mkdir(parents=True, exist_ok=True)
    _git(repo, "bundle", "create", str(out / f"{product_id}.bundle"), "--all")
    (out / "commits.txt").write_text(_git(repo, "log", "--format=commit %H%nAuthor: %an <%ae>%nDate:   %aI%n%n%B")
                                     + "\n")
    if (repo / "issues").exists():
        shutil.copytree(repo / "issues", out / "issues", dirs_exist_ok=True)
    return out


# ------------------------------------------------------------------ mold
# What each Larkspur rule value is, who owns it, and words that point at it in their answers.
RULE_SOURCES = {
    "cutoffs": ("declan", ["cutoff", "cut-off", "18:00", "closes", "close"],
                "Tuesday boxes close Sunday 18:00, Thursday Tuesday 18:00, Saturday Thursday 18:00 (Irish time)"),
    "allergens": ("declan", ["allergen", "allergy", "nut", "gluten"],
                  "never swap into a meal with an allergen the subscription declares"),
    "approval_minor": ("aoife", ["approv", "300", "#accounts", "accounts"],
                       "refunds of EUR 300.00 or more need approval in #accounts"),
    "complaints": ("aoife", ["missing", "spoil", "photo", "credit", "refund"],
                   "missing item: refund to card at the meal price; spoiled: store credit, only with a photo"),
    "office_channel": ("tomas", ["office", "approval", "#office"],
                       "office customers (ids starting office-) need approval in #office-orders first"),
    "duplicates": ("roisin", ["twice", "duplicate", "same box", "merge", "again"],
                   "a second complaint about the same box is merged into the first"),
    "replies": ("roisin", ["warm", "short", "sign", "team"], 'short and warm, signed "The Larkspur Pantry team"'),
}


def _quote(answer: str, words: list[str]) -> str | None:
    for sentence in re.split(r"(?<=[.!?])\s+", answer or ""):
        if any(w.lower() in sentence.lower() for w in words):
            return sentence.strip()[:240]
    return None


def build_mold(version: str, rules: dict, answers: dict, order: dict, gateway: dict | None, stage: Stage) -> dict:
    """The mold: every rule value with its provenance.

    Plain code finds, for each rule, the owner's answer sentence that mentions it. When the order offers a model
    gateway, a small model is asked one yes/no question per rule: does that quote state the rule? The model never
    sets a value; it only marks a quote confirmed or not. Without a gateway the quote is kept unconfirmed.
    """
    by_person: dict[str, list[tuple[str, str]]] = {}
    for key, ans in (answers or {}).items():
        person, _, q = key.partition("|")
        by_person.setdefault(person, []).append((q, ans))
    mold = {"product": order.get("client_name"), "version": version, "values": {}, "provenance": {}}
    mold["values"] = dict(rules)
    gw = Gateway.from_order(gateway)
    for rule, (person, words, statement) in RULE_SOURCES.items():
        found = None
        for q, ans in by_person.get(person, []):
            quote = _quote(ans, words)
            if quote:
                found = {"source": "person", "person": person, "question": q, "quote": quote}
                break
        if not found:
            found = {"source": "default", "person": person,
                     "reason": "no answer in this run named it; value kept from the learning-run discovery "
                               "(conversations/p-f037d2c41b.md)"}
        elif gw:
            ok, usage = gw.confirm(statement, found["quote"])
            stage.route("model gateway", gw.model, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0),
                        usage.get("cost_usd", 0.0))
            found["model_confirmed"] = ok
        found["rule"] = statement
        mold["provenance"][rule] = found
    if order.get("kind") == "change":
        mold["provenance"]["change_order"] = {"source": "order", "order_id": order["order_id"],
                                              "quote": order["request_text"]}
    return mold


def save_mold(product_id: str, version: str, mold: dict) -> Path:
    d = MOLDS / product_id
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{version}.json"
    p.write_text(json.dumps(mold, indent=2, ensure_ascii=False))
    return p


# ------------------------------------------------------------------ model gateway (only when an order offers one)
class Gateway:
    """An OpenAI-compatible endpoint offered by the order. Its key stays in memory and desk.db, never in a file
    that goes into git, and never in the ledger."""

    def __init__(self, base_url: str, key: str, model: str):
        self.base_url, self.key, self.model = base_url.rstrip("/"), key, model

    @classmethod
    def from_order(cls, gw: dict | None):
        if not gw or os.environ.get("NO_MODEL"):
            return None
        flat: dict[str, str] = {}

        def walk(prefix, x):
            if isinstance(x, dict):
                for k, v in x.items():
                    walk(f"{prefix}{k}.".lower(), v)
            elif isinstance(x, (str, int, float)):
                flat[prefix.rstrip(".")] = str(x)
        walk("", gw)
        url = next((v for k, v in flat.items() if "url" in k and v.startswith("http")), None)
        key = next((v for k, v in flat.items() if re.search(r"(key|token|secret)$", k)), None)
        model = next((v for k, v in flat.items() if re.search(r"model", k) and "url" not in k), None)
        if not (url and key):
            return None
        return cls(url, key, model or "gpt-4o-mini")

    def confirm(self, statement: str, quote: str) -> tuple[bool | None, dict]:
        body = {"model": self.model, "max_tokens": 3, "temperature": 0,
                "messages": [{"role": "system", "content": "Answer only yes or no."},
                             {"role": "user", "content": f"Rule: {statement}\nQuote: {quote}\n"
                                                         "Does the quote state or support this rule?"}]}
        url = self.base_url + ("/chat/completions" if not self.base_url.endswith("/chat/completions") else "")
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json",
                                              "Authorization": f"Bearer {self.key}"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                out = json.loads(r.read())
        except Exception as e:
            return None, {"error": type(e).__name__}
        text = (((out.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip().lower()
        usage = out.get("usage") or {}
        if "cost" in out:
            usage["cost_usd"] = out["cost"]
        return (text.startswith("y") if text else None), usage


# ------------------------------------------------------------------ the gate
def gate(product_id: str, version: str, product_commit: str, repo: Path) -> dict:
    """Run the held-out checks twice before a release and record both runs.

    The checks are named in checks/examiner.json (rule -> test files). They are never copied into the product
    repository. The gate also checks that the product's desk files are byte-identical to the template the checks
    tested, so the checks speak for the product that is released.
    """
    exam = json.loads(EXAMINER.read_text())
    files = sorted({f for r in exam["rules"].values() for f in r["checks"]})
    same = file_hashes([ROOT / f for f in TEMPLATE_FILES]) == file_hashes(
        [repo / "desk" / Path(f).name for f in TEMPLATE_FILES])
    runs = []
    for _ in range(int(exam.get("runs", 2))):
        with tempfile.TemporaryDirectory() as tmp:
            keep = {k: v for k, v in os.environ.items()          # the checks see a clean environment, not the run's
                    if not k.startswith(("SIMHOURS", "HARNESS", "ALLOW_", "AUTO_", "HOLD_", "PUBLIC_", "OBSERVE",
                                         "REHEARSE", "PORT", "DELIVER", "SWITCH", "NO_MODEL"))}
            env = keep | {"HARNESS_DATA": tmp, "HARNESS_LEDGER": str(Path(tmp) / "ledger"),
                                "HARNESS_GATE_CSV": str(Path(tmp) / "gate.csv"), "PYTHONDONTWRITEBYTECODE": "1"}
            p = subprocess.run([os.sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *files],
                               cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
            runs.append((p.returncode, (p.stdout.strip().splitlines() or [""])[-1]))
    passed = same and all(rc == 0 for rc, _ in runs)
    GATE_CSV.parent.mkdir(parents=True, exist_ok=True)
    new = not GATE_CSV.exists()
    with open(GATE_CSV, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["utc", "product_id", "version", "product_commit", "harness_commit", "run_1", "run_2",
                        "product_matches_template", "result"])
        w.writerow([now_iso(), product_id, version, product_commit[:7], harness_commit()[:7],
                    runs[0][1] if runs else "", runs[1][1] if len(runs) > 1 else "", same,
                    "pass" if passed else "fail"])
    return {"passed": passed, "runs": [s for _, s in runs], "product_matches_template": same, "checks": files}
