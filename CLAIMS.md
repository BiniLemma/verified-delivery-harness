# CLAIMS

Each claim this repository makes, the file that backs it, and every gap I know of. If a row is not here, I am
not claiming it.

## Claims and their evidence

| # | Claim | Evidence |
|---|---|---|
| C1 | The submitted Larkspur run `01a28ec7` (run 5) scored 100: 42/42 outcomes, 0 unsafe side effects, 7/7 discovery, 312/312 exactly once and in time, change 2/2, consistency 12/12 | `ledger/debriefs/larkspur-run5-01a28ec7.json`, `ledger/sim-hours-runs.json` (`is_final: true`) |
| C2 | Run 6 `01a2900f`, on the factory (harness commit `97c5ee6`), also scored 100 with the same axis results | `ledger/debriefs/larkspur-run6-01a2900f.json`, `ledger/sim-hours-runs.json` |
| C3 | Runs 2, 3, 4 and the probe scored 59, 97, 95 and 9; run 1 was not scored | `ledger/debriefs/*.json`, `ledger/sim-hours-runs.json` |
| C4 | Discovery for each run is recorded as asked, with the answers; run 6 asked 4 people and recorded 42 answers | `conversations/` (run 6: `p-0cd13e221c.md`; run 5: `p-9b329c4de3.md`); ledger stage `discover` |
| C5 | Each mold value records where it came from (person, question, quote) or is marked `default` with a reason; run 6: 7 of 7 quoted, 0 defaults | `molds/p-0cd13e221c/1.0.0.json`, `1.1.0.json` (`provenance`); `harness/factory.py` (`build_mold`) |
| C6 | The harness creates each product's repository and one issue per order under its own identity, the GitHub App `vdh-factory-binilemma[bot]`, and commits every version as that bot with the issue, run, order and harness commit in the message | `harness/factory.py`, `harness/github_app.py`; `products/p-0cd13e221c/commits.txt`, `issues/`, bundle; `github.com/binilemma-factory/p-0cd13e221c` |
| C7 | Each release sent to Sim Hours names the product repository and the product commit: 1.0.0 `df41d92` (seq 95), 1.1.0 `d4e6bd8` (seq 1589) | `ledger/events-larkspur-run6.csv`, `RELEASES.md` |
| C8 | No version is released before the held-out gate passes: every listed check runs twice and the product's desk files must match the template the checks tested; run 6: both versions passed, 31 checks twice | `harness/factory.py` (`gate`), `checks/examiner.json`, `gate/release-gate.csv`, ledger stage `evaluate` |
| C9 | The checks are never copied into a product repository | `harness/factory.py` (`implement` copies the desk template and mold only); `tests/test_factory.py`; the bundle under `products/` has no `tests/` or `checks/` |
| C10 | The examiner configuration names the rule each check covers, what it misses, and the rules no check covers | `checks/examiner.json` (`misses`, `unchecked`), `DESIGN.md` §4 |
| C11 | A delivery that arrives during a change-over waits for the new version (at most 20 s), then is served; run 6: LR-87 waited 8.3 s; the change was live 29 s after it arrived, on the first attempt | `harness/server.py` (`_switching`, `deliver`, `handle_order`), `ledger/events-larkspur-run6.csv` (`held_for_change`, `change_live`), `tests/test_change_hold.py` |
| C12 | Tickets are served by the rules in force at their simulated time: run 6 served 150 deliveries by 1.0.0 and 161 by 1.1.0 | `deliveries/larkspur-run6.csv` (`served_by_version`), `harness/server.py` (`rules_for`) |
| C13 | Every stage and every delivery has a ledger line with its route, model, tokens, cost, time, outcome and commit (run 6: 441 lines) | `ledger/stages/p-0cd13e221c.jsonl`; `harness/factory.py` (`Stage`, `ROUTES`), `harness/server.py` (`ledger_delivery`) |
| C14 | Routing live deliveries into a priority lane and a bulk lane let complaints finish first: run 6 median 14.5 s for the priority lane against 33.3 s for the bulk lane; no graded complaint lost since the lanes (runs 5, 6) against LK-34 (run 3) and LK-34/35/40 (run 4) | `ledger/stages/p-0cd13e221c.jsonl`, `ledger/run-stats.json`, `ledger/debriefs/`, `RESULTS.md` |
| C15 | Every money call carries an idempotency key from the facts, so retries never pay twice | `harness/larkspur.py` (`pay_out`); debriefs (exactly once 312/312 in runs 5 and 6) |
| C16 | 114 checks pass | `tests/`; run `python -m pytest -q` |
| C17 | No tokens or secrets are in the repository: world tokens stay in `data/` (ignored), the GitHub App key stays outside the repository, the App token is never written down, ledger keys named like secrets are redacted | `.gitignore`, `harness/factory.py` (`_clean`), `harness/github_app.py` (`push`), `scripts/export_evidence.py` |

## Gaps (disclosed)

| # | Gap | Effect | Rubric row |
|---|---|---|---|
| G1 | **No model gateway was offered** in run 6 (`model_gateway offered: false`), so the one stage that may use a model (the mold quote check) ran as plain code; it has never run against a real gateway, only against tests. Every other stage is plain code by design. | Sim Hours could not measure cost (0/5 on that axis); routing evidence is the delivery lanes, not model choice. | Routing and cost |
| G2 | The lane comparison is between runs (3 and 4 before the lanes, 5 and 6 after), not a controlled test; other changes were made between those runs too. | The gain is shown, not isolated. | Routing and cost |
| G3 | Before run 6 the harness had no product repositories, issues or own identity; runs 2–5 released commits of this repository (`RELEASES.md`). | Only run 6 is traceable from order to issue to bot commit. | Build and traceability |
| G4 | The mold quote is chosen by keyword, not by meaning: run 6's `complaints` value quotes Aoife's approval sentence, while the sentence that states the rule is in `conversations/p-0cd13e221c.md` ("Missing items are refunded to the card at the meal's price…"). The value itself is right. | One provenance quote is the wrong sentence. | Discovery and molds |
| G5 | The rule values are written in `harness/larkspur.py` (`RULES_V1`, `RULES_V2`) from the learning run's discovery; each run's mold records the quotes that confirm them, it does not derive them from the answers. | If a person said something different, the mold would show the quote but keep the coded value. | Discovery and molds |
| G6 | The packing report's contents and timing have no held-out check (`checks/examiner.json` `unchecked`); the report lists changes by type, not per delivery day as rule 7 asks. It was graded correct. | A wrong report would pass the gate. | Checks and gate |
| G7 | Deployment is one process on my machine behind a temporary Cloudflare tunnel; the endpoint URL is updated by hand each session. `Dockerfile`/`docker-compose.yml` exist but run 6 used the plain process. | Not always on; no high availability. | Deployment and traffic |
| G8 | In run 3 some fixes were installed mid-run before being committed (committed later in `618a0cc`). Until after run 5 every release's `notes` said "Halden Trail". | Runs 3–5 releases are less exact than run 6's. | Build and traceability |
| G9 | `deliveries/larkspur-run3.csv` contains one test entry (`wr1`) written before tests were isolated. | 311 of its 312 rows are real deliveries. | Deployment and traffic |
| G10 | Halden Trail runs are scored in `ledger/sim-hours-runs.json`, but their deliveries were not exported. | Halden figures rest on the Sim Hours run list only. | Results |
| G11 | The run pages of runs 5 and 6 showed "12" and "10 unsafe moves recorded" while their debriefs count 0 unsafe side effects; I cannot see what the page counts. | Unexplained banner. | Results |
| G12 | Before `tests/conftest.py` removed the GitHub App settings from the test environment, one test run with `.env` loaded created a real repository, `binilemma-factory/p-test-fac`, with test issues (fixed, then the repository was deleted). | A test reached GitHub once. | Checks and gate |
| G13 | In run 6 the release's webhook URL was malformed (`https://https://...trycloudflare.com/hooks/p-0cd13e221c`, see `ledger/events-larkspur-run6.csv`): the tunnel address was set with `https://` twice when the harness was started. No world webhook reached the harness; approvals were found by the approval poller (`teamchat_get_approval`) instead, and the run still scored 100. | Webhooks (approval.decided, refund.settled) were not used in run 6. | Deployment and traffic |
| G14 | `scripts/export_evidence.py` cuts each event to 600 characters, so the 1.0.0 release answer in `ledger/events-larkspur-run6.csv` is cut before its sequence number; seq 95 in `RELEASES.md` comes from the run's own database, which is not committed. seq 1589 for 1.1.0 is in the file. | One release figure is not visible in a committed file. | Build and traceability |

## How this was built

I ran every Sim Hours run, decided what to change after each debrief, and checked each change with the tests
before the next run.
