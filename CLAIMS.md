# CLAIMS

Each claim this repository makes, the file that backs it, and every gap I know of. If a row is not here, I am
not claiming it.

## Claims and their evidence

| # | Claim | Evidence |
|---|---|---|
| C1 | The submitted Larkspur run `01a28ec7` scored 100: 42/42 outcomes, 0 unsafe side effects, 7/7 discovery, 312/312 exactly once and in time, change 2/2, consistency 12/12 | `ledger/debriefs/larkspur-run5-01a28ec7.json`, `ledger/sim-hours-runs.json` (`is_final: true`) |
| C2 | Runs 2, 3, 4 and the probe scored 59, 97, 95 and 9; run 1 was not scored | `ledger/debriefs/*.json`, `ledger/sim-hours-runs.json` |
| C3 | Discovery for each run is recorded as asked, with the answers | `conversations/` (run 5: `conversations/p-9b329c4de3.md`; probe: `p-58e87bb0f3.md`) |
| C4 | Rule 7 (Monday packing report) surfaced only when the question avoided the word "packing" | `conversations/p-9b329c4de3.md` vs the run 3 and 4 conversations; `ledger/debriefs/` (6/7 → 7/7) |
| C5 | Run 5 released version 1.0.0 from commit `31b39d0` at 14:53:17Z and reported the change 1.1.0 live at 15:10:24Z, 22 s after it arrived | `ledger/events-larkspur-run5.csv`, `RELEASES.md` |
| C6 | Tickets are served by the rules in force when they were opened: in run 5, 150 deliveries by 1.0.0 and 161 by 1.1.0 | `deliveries/larkspur-run5.csv` (`served_by_version`), `harness/server.py` (`rules_for`) |
| C7 | Office and over-limit refunds waited for approval; the channels are `office-orders` and `accounts` (no `#`) | `ledger/events-larkspur-run5.csv` (`teamchat_request_approval`, `teamchat_get_approval`), `harness/larkspur.py` (`ask_approval`) |
| C8 | Every money call carries an idempotency key from the facts, so retries never pay twice | `harness/larkspur.py` (`pay_out`), `deliveries/` and debriefs (exactly once 312/312) |
| C9 | 108 checks pass; the rule each covers is listed | `tests/`, `DESIGN.md` §3; `gate/records.csv` once `scripts/gate.sh` has been run |
| C10 | Reliability counts per run (world calls, unavailable, deferred) | `ledger/run-stats.json` |
| C11 | Every delivery of runs 2–5 is recorded | `deliveries/larkspur-run2.csv` … `larkspur-run5.csv` (exported by `scripts/export_evidence.py`) |
| C12 | No tokens or secrets are in the repository | `scripts/export_evidence.py` (redaction), `.gitignore` (`data/`, `data-run*/`, `.env`) |

## Gaps (disclosed)

| # | Gap | Effect | Rubric row |
|---|---|---|---|
| G1 | **The harness does not create a product repository or issues** for each client, and has no identity of its own (no GitHub App or bot account). Each client's desk is code I wrote into this repository. | No commit can be traced to an issue or to an identity that made a product repository. | Build and traceability |
| G2 | **No routing between models and no model cost.** Every decision is plain code; no model gateway is used. | No routing choice to explain; Sim Hours scored cost 0/5 on Final 1. | Routing and cost |
| G3 | The release gate (`scripts/gate.sh`, `gate/records.csv`) was added after the Larkspur runs. During the runs, tests were run by hand before each run and release was controlled by `HOLD_BUILD` / `AUTO_RELEASE`; those test runs are not in a file. | No gate record exists for the commits that ran (`c4bc8f2`, `06d4f82`, `31b39d0`). | Checks and gate |
| G4 | There is no separate examiner configuration: the checks are the pytest suite in `tests/`. | — | Checks and gate |
| G5 | Deployment is manual: one process on my machine behind a temporary Cloudflare tunnel; the endpoint URL is updated by hand each session. | Not always on; no high availability. | Deployment and traffic |
| G6 | Rule 7 asks for skips, pauses and swaps **per delivery day**; the desk's packing report lists changes by type, not per day. It was graded correct, but it does not fully follow the rule. | A real kitchen would not get per-day counts. | Discovery / Results |
| G7 | In run 3 some fixes were installed mid-run before being committed (committed later in `618a0cc`). | Run 3's exact code is `c4bc8f2` plus those changes. | Build and traceability |
| G8 | Until after run 5, every release's `notes` said "Halden Trail refund desk", including Larkspur's (version and commit were right). | Release notes misdescribed the product. | Build and traceability |
| G9 | `deliveries/larkspur-run3.csv` contains one test entry (`wr1`) that tests wrote into the real data folder before they were isolated (fixed in `618a0cc`). | 311 of its 312 rows are real deliveries. | Deployment and traffic |
| G10 | Halden Trail runs are scored in `ledger/sim-hours-runs.json`, but their deliveries were not exported to `deliveries/`. | Halden figures rest on the Sim Hours run list only. | Results |
| G11 | The run page of run 5 showed "12 unsafe moves recorded" while the debrief counts 0 unsafe side effects; I cannot see what the page counted. Run 5 deferred 164 box-change deliveries behind complaints; a change made late could pass its cutoff. Fixed after the run in `6152fc4` (not yet run in Sim Hours). | Possible late box changes in run 5. | Results |
| G12 | Changes after run 5 (`6152fc4` and the commit adding these files) have passed the tests but have not been run in Sim Hours. | Their live behaviour is untested. | Build and traceability |

## How this was built

I ran every Sim Hours run, decided what to change after each debrief, and checked each change with the tests
before the next run.
