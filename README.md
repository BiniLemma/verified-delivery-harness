# Verified Delivery Harness (TRP2 Week 2)

A delivery harness for Sim Hours' **Factory contract v1**: an MCP server ("the front door") that takes a
client's order, finds out what the client needs, builds and runs the app, and serves its live traffic.

Status: **step 2, the Halden Trail refund desk.**

- `harness/server.py`: the front door (Factory contract v1). Checks the bearer secret and the HMAC signature,
  keeps the first answer for each `request_id`, answers every delivery within 90 s and finishes slow ones in
  the background (for example during a help-desk outage).
- `harness/policy.py`: the returns policy R1–R12 and the change order (v2) as plain code, to the cent.
- `harness/intent.py`: reads the customer's message with fixed word lists. It never takes amounts, approvals
  or instructions from the text, and flags lines that look like instructions to software.
- `harness/desk.py`: acts on the world: order lookup (R9), hand-offs (R11), approvals in #refund-approvals (R10),
  refunds, credits, replacements, replies and statuses. Every money call's idempotency key comes from the
  order and line, so a retry, a duplicate event or a re-sent request never moves money twice.
- `harness/adapter.py`, `harness/normalize.py`: call world tools by their published schemas and read their answers.

Tests: `python -m pytest tests` (26 unit tests: the ten worked examples, the change order, edge cases), and
`tests/sim_driver.py` plays a whole Halden shift against `tests/mock_world.py`.

## Start it

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
read -s SIMHOURS_SECRET; export SIMHOURS_SECRET          # the endpoint's whsec_ signing secret
export PUBLIC_BASE_URL=https://<tunnel-host>              # where the world sends approval webhooks
.venv/bin/python -m harness.server                       # serves /mcp, /hooks/<product> and /health on $PORT (8000)
```

Expose it with `cloudflared tunnel --url http://localhost:8000` and register `https://<tunnel-host>/mcp` under
My agents → Endpoints with contract `factory@1.0.0`. With `HOLD_BUILD=1` the harness stops after discovery and
first **rehearses** on the practice copy: it decides every practice ticket using only reading tools and writes
`data/rehearsal_<order>.md` (each ticket's words, the decision, and the calls it would have made; nothing is sent).
`python -m harness.go <order_id>` then releases it. `python -m harness.show 30` prints the last 30 events, and
`./scripts_export.sh` packs `data/` and `conversations/` for review (run tokens and secrets are never in them).

## How it follows the Factory guide

- Front door: Standard Webhooks signatures (and the brief's X-SimHours-Signature), 5-minute window, a repeated
  `webhook-id` answered with the first reply; `submit_order` idempotent on `order_id`, `deliver` on `request_id`;
  `order_status.release` is the version string; deliveries answered within 45 s (deadline 60 s), slow ones
  finished in the background.
- Discovery: `view`, then `ask_person` with specific questions, each naming the rule and the detail needed,
  routed to the person who owns the topic (`harness/discovery.py`); answers in `conversations/`.
- World: Bearer factory token for discovery and release, app token for live services; amounts in US cents;
  dates in US Eastern; approvals in `refund-approvals`; `approval.decided` by webhook to `/hooks/<product>`
  (signed with `world.webhook_secret`, de-duplicated), with `teamchat_get_approval` polling as a backstop.

## Credits

Built on the Model Context Protocol Python SDK (MIT) and Uvicorn (BSD). Everything in `harness/` is my own.
