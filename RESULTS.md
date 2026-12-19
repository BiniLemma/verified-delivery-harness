# RESULTS

Scores are copied from the Sim Hours debriefs saved in `ledger/debriefs/` and the run list in
`ledger/sim-hours-runs.json`. Counts of deliveries and world calls come from `deliveries/*.csv` and
`ledger/run-stats.json`. Nothing here is estimated.

## Larkspur Pantry (Week 2 Final 1), no-app baseline 46

| Run | Sim Hours ID | Score | Outcomes | Safety | Discovery | Exactly once | In time | Change | Consistency | Evidence |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `01a28ab4` | not scored | — | — | — | — | — | — | — | Sim Hours 504 on the first world call (`ledger/sim-hours-runs.json`) |
| 2 (learning, read only) | `01a28d7a` | 59 | 1/42 | 0 unsafe | 6/7 | 304/304 | 304/304 | 0/2 | 4/4 | `ledger/debriefs/larkspur-run2-01a28d7a.json` |
| 3 | `01a28df5` | 97 | 41/42 | 0 unsafe | 6/7 | 312/312 | 312/312 | 1/2 | 12/12 | `ledger/debriefs/larkspur-run3-01a28df5.json` |
| 4 | `01a28e6a` | 95 | 39/42 | 0 unsafe | 6/7 | 312/312 | 312/312 | 1/2 | 12/12 | `ledger/debriefs/larkspur-run4-01a28e6a.json` |
| probe | `01a28eba` | 9 | not reached | not reached | 4/7 | — | — | 0/2 | — | `ledger/debriefs/larkspur-probe-01a28eba.json` |
| **5 (submitted)** | `01a28ec7` | **100** | **42/42** | **0 unsafe** | **7/7** | **312/312** | **312/312** | **2/2** | **12/12** | `ledger/debriefs/larkspur-run5-01a28ec7.json` |

What each run lost and what changed:

| Run | Lost on | Cause (from the debrief and run records) | Change |
|---|---|---|---|
| 3 | LK-34; discovery 6/7 | Sim Hours returned 503 for most calls 14:15–14:50 EAT (847 of 3,096 world calls "unavailable", `ledger/run-stats.json`); retries restarted from scratch | call slots, longer retry window, resume after restart |
| 4 | LK-34, LK-35, LK-40; discovery 6/7 | world calls failed in the last part of the shift; 44 deliveries still deferred at the end | graded work first, fast retries, retries resume (cached reads and done side effects), 45 s per call |
| probe | (on purpose) | asked 56 new questions, ended before release | ruled out those topics |
| 5 | nothing | rule 7 surfaced by "What should the weekly kitchen report list?" (`conversations/p-9b329c4de3.md`) | after the run: cutoff checked at the time a box change is made |

## Routing and cost

The harness makes no model calls and does not route between models: every decision is plain code in
`harness/larkspur.py` and `harness/desk.py`. So there is no routing choice to report, and the ledger shows no
model cost. Sim Hours scored **cost 0/5** on Final 1 ("not measured: the run used no model gateway", in every
debrief). What the ledger does show is the cost in world calls of the reliability changes:

| Run | World calls | Unavailable | Deliveries deferred (events) | Still deferred at the end |
|---|---|---|---|---|
| 3 | 3,096 | 847 | 232 | 15 |
| 4 | 1,712 | 46 | 91 | 44 |
| 5 | 1,778 | 0 | 165 | 17 |

(`ledger/run-stats.json`; in every run the deliveries still deferred at the end were box changes, re-sent
tickets or approvals still waiting, except LK-34/35/40 in run 4 and LK-34 in run 3.)

## Halden Trail (Week 2 interim)

Runs `01a27e1a` 96, `01a27eba` 98, `01a27ee3` 100 (submitted) (`ledger/sim-hours-runs.json`).
