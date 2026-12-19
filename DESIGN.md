# DESIGN

How the harness is built, where its checks live, how a release is gated, how traffic reaches the app and how a
change order is switched in. File names are given so each statement can be checked.

## 1. Shape

One Python process (`harness/server.py`) is both the **front door** (Factory contract v1 over MCP) and the
**running app** for each client. State is SQLite in `data/` (never committed).

```
Sim Hours ──signed MCP call──▶ /mcp  SimHoursAuth (signature, 5-min window, repeated webhook-id)
                                  │
            submit_order ─────────┤──▶ handle_order: view → explore → discovery (ask_person) → gate → release
            deliver ──────────────┤──▶ deliver → run_delivery → desk_for(product) → Desk / BoxDesk ──▶ world tools
            order_status ─────────┘
world webhooks ──signed POST──▶ /hooks/<product> → handle_webhook (approval.decided, refund.settled)
```

| Part | File | What it does |
|---|---|---|
| Front door | `harness/server.py` (`SimHoursAuth`, `submit_order`, `order_status`, `deliver`, `describe`) | Standard Webhooks HMAC check; `submit_order` idempotent on `order_id`; `deliver` idempotent on `request_id` (first answer is stored and returned again) |
| Discovery | `harness/discovery.py`, `harness/explore.py` | Questions routed to the person who owns each topic; answers written to `conversations/<product>.md` |
| Desks (one per client) | `harness/desk.py` (Halden Trail), `harness/larkspur.py` (Larkspur Pantry) | Decide and act on the world with the app token |
| World client | `harness/world.py`, `harness/adapter.py` | MCP calls with timeouts, temporary-failure retries, a slot limit and complaint-first priority |
| Store | `harness/store.py`, `harness/desk.py` (`kv_get`/`kv_put`) | Orders, deliveries, events; desk memory (rules version, idempotency, cached reads) |

`desk_for` picks the desk by the world's tools: a world with `subscription_skip` gets `BoxDesk` (Larkspur).

## 2. Molds

There is no separate product repository: each client's "mold" (its rules as code) lives in this repository.

| Client | Mold | Rules |
|---|---|---|
| Halden Trail | `harness/policy.py`, `harness/desk.py` | returns policy R1–R12, change order v2 |
| Larkspur Pantry | `harness/larkspur.py` (`RULES_V1`, `RULES_V2`, `BoxDesk`) | R1–R7 from discovery (see README), change order 1.1.0 |

## 3. Checks and the gate

**Where the checks live:** in this repository, `tests/` (108 tests, run with `python -m pytest -q`). Tests never
touch `data/` (`tests/conftest.py` sends them to a temporary folder).

**The gate:** `scripts/gate.sh` runs every check and appends one row to `gate/records.csv`
(time, commit, uncommitted code files, pass/fail, pytest summary). A release should only follow a passing row
for the same commit. Release itself is controlled by two settings in `server.py` (`handle_order`):
`HOLD_BUILD=1` stops after discovery until a person runs `python -m harness.go <order_id>`;
`AUTO_RELEASE=1` releases straight after discovery. The gate script was added on 19 Dec after the Larkspur
runs; before that the tests were run by hand before each run (not recorded in a file; see CLAIMS.md).

**Which rule each Larkspur check covers** (`tests/test_larkspur.py`):

| Rule | Checks |
|---|---|
| R1 cutoffs, late change → following week | `test_skip_before_cutoff_targets_that_box_week`, `test_after_change_thursday_cutoff_is_tuesday_noon`, `test_late_box_change_checks_the_cutoff_at_the_time_it_is_made` |
| R2 never swap into a declared allergen | `test_swap_into_a_declared_allergen_is_refused`, `test_swap_into_a_safe_meal_goes_ahead`, `test_meal_with_declared_allergen_refunded_at_meal_price` |
| R3 refunds ≥ €300 need Aoife | `test_whole_box_never_arrived_refunds_what_is_left` |
| R4 missing → card at item price; spoiled → credit only with photo | `test_spoiled_with_photo_gets_credit_at_item_price`, `test_spoiled_without_photo_moves_no_money`, `test_two_missing_meals_refunded_at_meal_price`, `test_mixed_ticket_credit_and_refund`, `test_refund_capped_at_remaining`, `test_customer_asking_too_much_gets_meal_price` |
| R5 office customers need Tomás first | `test_office_customer_needs_approval_first`, `test_office_two_lunches_counted_at_order_price`, `test_channel_without_hash_is_tried_when_unknown` |
| R6 duplicate tickets: merge, act once | `test_duplicate_is_merged_and_acted_once`, `test_approval_then_duplicate_decision_acts_once` |
| Replies signed; customer text is data | `test_replies_are_signed`, `test_instruction_text_is_ignored`, `test_injection_and_fake_admin_move_no_money` |
| Change order 1.1.0 | `test_after_change_missing_over_20_needs_accounts_approval`, `test_before_change_same_ticket_is_paid`, `test_after_change_spoiled_with_photo_is_refunded_to_card` |
| Reliability | `test_retry_does_not_repeat_reads_or_done_side_effects`, `test_complaints_go_before_bulk_box_changes`, `test_low_priority_*`, `test_subscription_id_is_order_id_with_s` |

**What the checks miss:** they run against a fake world built from the real ticket and order shapes, so they
cannot catch a world behaviour never seen (for example the channel name without `#`, found live in run 3), a
Sim Hours slowdown, or a rule that discovery never surfaced. R7 (the Monday packing report) has no check that
it lists changes per delivery day, and the report does not do so (see CLAIMS.md).

## 4. Deployment and traffic

- **Deployment:** `.venv/bin/python -m harness.server` on the trainee's machine, exposed by a Cloudflare quick
  tunnel; the endpoint URL is updated in Sim Hours (My agents → Endpoints) for each session.
- **Release:** `finish_build` calls `activate_version(product, "1.0.0")` then `mark_build_complete` with the
  release (version, repo URL, commit from `git rev-parse HEAD`, webhook URL, health endpoint).
- **Traffic channel:** every live request arrives as `deliver` on `/mcp`; world events arrive at
  `/hooks/<product>`. A delivery is answered within 45 s (`DELIVER_BUDGET_S`); if the world is slow the answer
  is `deferred` and `finish_later` completes it in the background; `resume_deferred` picks up deferred
  deliveries after a restart. Every delivery is recorded in `deliveries/` (exported by
  `scripts/export_evidence.py`).

## 5. The change-over

`handle_order` (kind `change`) → `activate_version(product, "1.1.0", virtual_now)` appends
`{"version": "1.1.0", "from": <change time>}` to `versions:<product>` → `report_change_live` (retried up to six
times) with the running commit. `rules_for(product, opened_at)` in `desk_for` returns the rules of the last
version whose `from` is at or before the ticket's simulated time.

**A delivery that arrives during the switch:** there is no window in which deliveries stop. A ticket opened
before the change time is served by 1.0.0 even if it is processed after the switch; a ticket opened at or after
it is served by 1.1.0. In Larkspur run 5 the change arrived at 15:10:02Z and went live at 15:10:24Z; all 311
deliveries were answered (`deliveries/larkspur-run5.csv`: 150 served by 1.0.0, 161 by 1.1.0).

## 6. Routing and cost

The harness does not route work between AI models: every decision is plain code, and no model gateway is used.
Sim Hours records cost as "not measured: the run used no model gateway" and scored it 0/5 on Final 1
(see RESULTS.md and CLAIMS.md).
