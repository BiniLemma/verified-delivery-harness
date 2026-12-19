# ledger/

The record of what the harness did in each run, exported from its own database and from Sim Hours.

| File | What it holds | Source |
|---|---|---|
| `sim-hours-runs.json` | every run on endpoint `binyam-harness`: id, scenario, start/close, score, tier, submitted (`is_final`) | Sim Hours run list, exported 19 Dec 2026 |
| `debriefs/*.json` | each Larkspur run's graded axes, misses and baseline | Sim Hours debrief of that run id |
| `events-larkspur-run2..5.csv` | orders received, releases (`mark_build_complete` with version and commit), the change order and `report_change_live`, approvals, the packing report | the run's `data/harness.db` via `scripts/export_evidence.py` |
| `run3-change-live-resend.md` | the hand re-send of `report_change_live` in run 3 and Sim Hours' answer (seq 2245) | `data/explore_larkspur-change-1/tried.md` |
| `run-stats.json` | per run: world calls, unavailable answers, deferred deliveries, finished later | counted from each run's `data/harness.db` |
