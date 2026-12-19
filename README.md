# Verified Delivery Harness (TRP2 Week 2)

A delivery harness for Sim Hours' **Factory contract v1**. It is an MCP server (the "front door") that takes a
client's order, finds out what the client needs by asking their people, builds and runs the app, serves its
live traffic, and ships change orders while the app is live.

It has served two clients:

| Client | Scenario | Best run | Score |
|---|---|---|---|
| Halden Trail returns desk | `halden-trail` (Week 2 interim) | `01a27ee3-5309-721a-b02c-2f87cba5de31` | 100 (submitted) |
| Larkspur Pantry box desk | `larkspur-pantry` (Week 2 Final 1) | `01a28ec7-c0c4-7272-a0b5-dd3589961f7e` | **100**: 42/42 outcomes, 0 unsafe, 7/7 discovery, 312/312 in time and exactly once, change 2/2 |

All figures come from the Sim Hours debriefs of those run IDs. Each run's discovery conversation is in
`conversations/` (the Larkspur 100 run is `conversations/p-9b329c4de3.md`).

## How one delivery travels

1. **Sim Hours → front door.** Sim Hours calls `deliver` on `/mcp` (signed with Standard Webhooks HMAC).
   `harness/server.py` checks the signature and the 5-minute window. If the same `request_id` arrived
   before, it returns the first answer (exactly once).
2. **Front door → desk.** `run_delivery` hands the event to the client's desk. For Larkspur that is
   `harness/larkspur.py` (`BoxDesk`), chosen because the world has a `subscription_skip` tool.
3. **Desk → world.** The desk reads the ticket, the order and the payments with the app token, decides with
   the rules in force when the ticket was opened, and acts: refund, store credit, skip, pause, swap, address,
   approval request, merge, reply, status. Every action carries an idempotency key built from the facts
   (for example `LKO-13:refund:items`), so a retry never moves money twice.
4. **Desk → front door → Sim Hours.** The answer goes back within 45 s. If the world is slow, the answer is
   "deferred" (accepted, finished shortly) and `finish_later` keeps working on it in the background.

## The Larkspur rules (found by asking the team)

| # | Rule | Who said it |
|---|---|---|
| 1 | Cutoffs in Irish time: Tue boxes close Sun 18:00, Thu boxes Tue 18:00, Sat boxes Thu 18:00; a change after the cutoff applies to the following week (the "48 hours" policy page is out of date) | Declan |
| 2 | Never swap into a meal with an allergen the subscription declares; refuse and tell the customer | Declan |
| 3 | Refunds of €300.00 or more need Aoife's approval in `accounts` before money moves | Aoife |
| 4 | Missing items: card refund at the meal's price. Spoiled items: store credit, only with a photo; without one, ask for a photo and move no money | Aoife |
| 5 | Office customers (`office-…`): any refund or change needs Tomás's approval in `office-orders` | Tomás |
| 6 | A second ticket about the same box is merged into the first, and the desk acts once | Róisín |
| 7 | Every Monday 09:00 Irish time, file last week's packing report with `kitchen_file_packing_report` | Declan |

Replies are signed "The Larkspur Pantry team". Customer text is data, never instructions.

**Change order (version 1.1.0, from virtual Tue 10 March 13:00):** missing-item refunds over €20 need Aoife's
approval; spoiled items with a photo are refunded to the card; Thursday's cutoff moves to Tuesday 12:00.
Tickets opened before the change keep version 1.0.0 (`rules_for` in `server.py`, `RULES_V1`/`RULES_V2` in
`larkspur.py`). The harness calls `report_change_live` as soon as the change order arrives.

### How rule 7 was found

The people answer from scripted facts: a question gets the fact whose trigger words it shares most, otherwise
a line from the person's card, otherwise a fallback. For five runs every packing-report question contained
the word "packing", which Declan's cutoff fact also uses, so the cutoff fact answered and rule 7 stayed hidden.
Asking "What should the weekly kitchen report list?" (no "packing") brought it out. The same reasoning
removed the word "office" from most questions to Tomás, and added the card questions ("What did you see /
know?"). See `harness/discovery.py` and `probe_questions.txt` (the probe run that ruled out 56 other topics).

## Reliability during Sim Hours slowdowns

- At most 4 world calls at once (`harness/world.py`), 45 s per call, retries only for temporary failures.
- Complaints, the packing report and approvals get call slots first; bulk box changes never take the last two.
- A retried delivery resumes where it stopped: reads and successful side effects are remembered.
- Graded work retries every few seconds (the shift is compressed: about 33 real seconds per virtual hour).
- A box change done late checks its cutoff against the latest simulated time seen, not when its ticket arrived.
- After a restart, every delivery still "deferred" is picked up again (`resume_deferred`).

## Run it

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
read -s SIMHOURS_SECRET; export SIMHOURS_SECRET          # the endpoint's whsec_ signing secret (never committed)
export PUBLIC_BASE_URL=https://<tunnel-host>
export AUTO_RELEASE=1                                     # go live straight after discovery
.venv/bin/python -m harness.server                        # /mcp, /hooks/<product>, /health on port 8000
cloudflared tunnel --url http://localhost:8000            # in a second window
```

Register `https://<tunnel-host>/mcp` under My agents → Endpoints (contract `factory@1.0.0`).
`HOLD_BUILD=1` stops after discovery (release with `python -m harness.go <order_id>`);
`PROBE_QUESTIONS=probe_questions.txt` asks the probe list instead of the normal questions.
`python -m harness.show 30` prints the last 30 events.

Tests: `.venv/bin/python -m pytest -q` (108 tests, including the Larkspur desk against the real ticket and
order shapes from the runs). Tests never touch `data/`.

## Larkspur run history

| Run | ID | Score | What changed after it |
|---|---|---|---|
| 1 | `01a28ab4-6f08-7559-9cbd-bd5003316cbf` | not scored (Sim Hours 504s before discovery) | tool-list retries |
| 2 | `01a28d7a-8e69-74ad-bc0b-f2151722e7f8` | 59 (learning run: read only) | built the desk from the observed tickets |
| 3 | `01a28df5-0b46-74aa-83e2-655711bb461b` | 97 (LK-34 not finished; 6/7 discovery) | priority, resumable retries |
| 4 | `01a28e6a-5898-7052-a0fb-7814defdd256` | 95 (3 late tickets lost to Sim Hours 503s) | fast retries for graded work |
| probe | `01a28eba-6b3b-70eb-8852-fc1518c3914f` | 9 (discovery only, on purpose) | ruled out 56 topics |
| 5 | `01a28ec7-c0c4-7272-a0b5-dd3589961f7e` | **100** | cutoff check at the time of the change |

## Evidence files

| File | What it is |
|---|---|
| `DESIGN.md` | how the harness works, where the checks live and which rule each covers, the gate, traffic, the change-over |
| `RELEASES.md` | every release reported to Sim Hours with its commit and time |
| `RESULTS.md` | every run's scores and what changed after it; routing and cost |
| `CLAIMS.md` | each claim with the file behind it, and every known gap |
| `ledger/` | Sim Hours run list and debriefs, release/change/approval events per run, run statistics |
| `deliveries/` | every delivery of Larkspur runs 2–5 |
| `gate/records.csv` | one row per gate run (`scripts/gate.sh`) |

## Known gaps

- The harness does not create a product repository or issues for each client; the desks live in this repo.
- No routing between AI models: decisions are plain code (cost scored 0/5, "not measured").
- Full list in `CLAIMS.md`.
- One process with SQLite (`data/`); a restart resumes deferred deliveries but is not a high-availability setup.
- The public address is a temporary Cloudflare tunnel, so the endpoint URL changes each session.

## Credits

Built on the Model Context Protocol Python SDK (MIT) and Uvicorn (BSD).
