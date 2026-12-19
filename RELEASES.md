# RELEASES

Every release the harness reported to Sim Hours, with the commit it ran. Times are UTC. Evidence for each line
is in `ledger/` (the `mark_build_complete` and `report_change_live` calls and their answers) and in
`ledger/sim-hours-runs.json`.

## Larkspur Pantry box desk (`larkspur-pantry`, Week 2 Final 1)

| Run (Sim Hours ID) | Release | Version | Commit | Released (UTC) | Sim Hours answer | Evidence |
|---|---|---|---|---|---|---|
| run 2 `01a28d7a` (learning run, read only) | build | 1.0.0 | `e0592c0` | 2026-12-19 09:30:03 | accepted | `ledger/events-larkspur-run2.csv` |
| run 3 `01a28df5` | build | 1.0.0 | `c4bc8f2` | 2026-12-19 11:14:17 | accepted, seq 117 | `ledger/events-larkspur-run3.csv` |
| run 3 `01a28df5` | change `larkspur-change-1` | 1.1.0 | `c4bc8f2` | change arrived 11:32:18; automatic reports failed (Sim Hours 503 / internal); re-sent by hand and accepted, seq 2245 | accepted | `ledger/events-larkspur-run3.csv`, `ledger/run3-change-live-resend.md` |
| run 4 `01a28e6a` | build | 1.0.0 | `06d4f82` | 2026-12-19 13:11:44 | accepted, seq 107 | `ledger/events-larkspur-run4.csv` |
| run 4 `01a28e6a` | change `larkspur-change-1` | 1.1.0 | `06d4f82` | 13:28:30 (arrived 13:28:28) | accepted, seq 1535 | `ledger/events-larkspur-run4.csv` |
| **run 5 `01a28ec7`** (submitted, 100) | build | 1.0.0 | **`31b39d0`** | **2026-12-19 14:53:17** | accepted, seq 95 | `ledger/events-larkspur-run5.csv` |
| **run 5 `01a28ec7`** | change `larkspur-change-1` | 1.1.0 | **`31b39d0`** | **15:10:24** (arrived 15:10:02) | accepted, seq 1408 | `ledger/events-larkspur-run5.csv` |

Run 1 (`01a28ab4`, 18 Dec) never reached release: Sim Hours returned 504 on the first world call. The probe
run (`01a28eba`) was ended before release on purpose (discovery only). Both are in `ledger/sim-hours-runs.json`.

**Notes, stated plainly**
- In run 3 some fixes were installed mid-run (call slots and longer retries during the outage, the channel
  name without `#`, the subscription id form) before they were committed; they were committed in `618a0cc`.
  So run 3's code was `c4bc8f2` plus those uncommitted changes.
- Until `release_notes` was added after run 5, every release's `notes` field said "Halden Trail refund desk",
  including Larkspur's. The version, commit and product id were correct.

## Changes after the submitted run (not yet run in Sim Hours)

| Commit | Change | Why |
|---|---|---|
| `6152fc4` | A box change checks its cutoff against the latest simulated time seen | run 5 deferred 164 box-change deliveries behind complaints (`ledger/run-stats.json`); a late change could land after a closed cutoff |
| this commit | `release_notes` names the client; swap picks the meal after "for/to/with"; meal names drop "next week"; `scripts/gate.sh`; evidence exports | found while writing DESIGN.md checks; run 5 sent "veggie option next week" as a meal name |

## Halden Trail returns desk (`halden-trail`, Week 2 interim)

Best run `01a27ee3` scored 100 and was submitted (`ledger/sim-hours-runs.json`); its desk is `harness/desk.py`
and `harness/policy.py`. Its run data was not exported to `deliveries/` (see CLAIMS.md).
