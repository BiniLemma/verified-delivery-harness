# deliveries/

Every delivery the harness answered in each Larkspur Pantry run, exported from the run's `data/harness.db` by
`scripts/export_evidence.py` (no tokens or secrets). One row per `request_id`:

`run_id, request_id, kind, ticket_id, order_id, virtual_now, status, served_by_version, summary, received_utc`

- `status`: `handled`, or `deferred` (accepted in time, finished in the background; a row still `deferred` was
  not finished when the run ended, or was waiting for an approval).
- `served_by_version`: the rules version that decided it (1.0.0 before the change order's time, 1.1.0 after).

| File | Run | Rows |
|---|---|---|
| `larkspur-run2.csv` | `01a28d7a` (learning run, read only: no actions) | 308 |
| `larkspur-run3.csv` | `01a28df5` | 312 (one is the test entry `wr1`, see CLAIMS G9) |
| `larkspur-run4.csv` | `01a28e6a` | 311 |
| `larkspur-run5.csv` | `01a28ec7` (submitted, 100) | 311 |
| `larkspur-run6.csv` | `01a2900f` (factory, 100) | 311 (3 `deferred` = waiting for approval at the time; then approved and refunded) |

Sim Hours counted 312 cases for runs 3–6 (`ledger/debriefs/`); the harness stores one row per `request_id`,
so a request delivered twice appears once here.

From run 6 each delivery also has its own ledger line (lane, world calls, time, outcome, version, commit) in `ledger/stages/<product>.jsonl`.
