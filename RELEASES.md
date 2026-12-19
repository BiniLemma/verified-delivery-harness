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

### Run 6 `01a2900f` (factory, scored 100): releases are commits in the product's own repository

From run 6 the harness builds each version in the product's repository
[`binilemma-factory/p-0cd13e221c`](https://github.com/binilemma-factory/p-0cd13e221c), made and committed by the
harness's GitHub App `vdh-factory-binilemma[bot]`, and releases **that** commit. A copy is attached in
`products/p-0cd13e221c/` (bundle, `commits.txt`, issues).

| Release | Version | Product commit | Issue | Run | Order | Harness commit | Gate (`gate/release-gate.csv`) | Released (UTC) | Sim Hours answer |
|---|---|---|---|---|---|---|---|---|---|
| build | 1.0.0 | `df41d92` | `#1` | `01a2900f` | `larkspur-order-1` | `97c5ee6` | pass: 31 passed, twice | 2026-12-19 20:51:32 | accepted, seq 95 |
| change | 1.1.0 | `d4e6bd8` | `#2` | `01a2900f` | `larkspur-change-1` | `97c5ee6` | pass: 31 passed, twice | 21:08:49 (arrived 21:08:20, gate 21:08:37) | accepted, seq 1589, first attempt |

Molds: `molds/p-0cd13e221c/1.0.0.json`, `1.1.0.json`. Ledger: `ledger/stages/p-0cd13e221c.jsonl`
(stages `mold`, `implement`, `evaluate`, `release` with these commits). Events: `ledger/events-larkspur-run6.csv`.

Run 1 (`01a28ab4`, 18 Dec) never reached release: Sim Hours returned 504 on the first world call. The probe
run (`01a28eba`) was ended before release on purpose (discovery only). Both are in `ledger/sim-hours-runs.json`.

**Notes, stated plainly**
- In run 3 some fixes were installed mid-run (call slots and longer retries during the outage, the channel
  name without `#`, the subscription id form) before they were committed; they were committed in `618a0cc`.
  So run 3's code was `c4bc8f2` plus those uncommitted changes.
- Until `release_notes` was added after run 5, every release's `notes` field said "Halden Trail refund desk",
  including Larkspur's. The version, commit and product id were correct.

## Changes between run 5 and run 6

All of these were in harness commit `97c5ee6`, which ran run 6.

| Commit | Change |
|---|---|
| `6152fc4` | a box change checks its cutoff against the latest simulated time seen |
| `c15694e` and the evidence commit | `release_notes` names the client; swap picks the meal after "for/to/with"; meal names drop "next week"; evidence exports |
| `97c5ee6` | the factory: product repository and issues under the GitHub App, molds with provenance, held-out gate twice per release, per-stage and per-delivery ledger, change-over hold |

## Halden Trail returns desk (`halden-trail`, Week 2 interim)

Best run `01a27ee3` scored 100 and was submitted (`ledger/sim-hours-runs.json`); its desk is `harness/desk.py`
and `harness/policy.py`. Its run data was not exported to `deliveries/` (see CLAIMS.md).
