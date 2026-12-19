# DESIGN

How the harness is built, how it makes each client's product repository, where its checks live, how a release
is gated, how traffic reaches the app, how a change order is switched in, and how work is routed. File names are
given so each statement can be checked. Run 6 (`01a2900f`, 19 Dec 2026, harness commit `97c5ee6`) is the run
every example below comes from.

## 1. Shape

One Python process (`harness/server.py`) is both the **front door** (Factory contract v1 over MCP) and the
**running app** for each client. Run state is SQLite in `data/` (never committed).

```
Sim Hours ──signed MCP call──▶ /mcp  SimHoursAuth (signature, 5-min window, repeated webhook-id)
                                  │
  submit_order ───────────────────┤──▶ handle_order: view → explore → discover (ask_person)
                                  │        → build_version: mold → implement (product repo, issue, bot commit)
                                  │          → evaluate (held-out gate, twice) → release
  deliver ────────────────────────┤──▶ deliver → run_delivery → desk_for(product) → BoxDesk ──▶ world tools
  order_status ───────────────────┘
world webhooks ──signed POST──▶ /hooks/<product> → handle_webhook (approval.decided, refund.settled)
```

| Part | File | What it does |
|---|---|---|
| Front door | `harness/server.py` (`SimHoursAuth`, `submit_order`, `order_status`, `deliver`, `describe`) | Standard Webhooks HMAC check; `submit_order` idempotent on `order_id`; `deliver` idempotent on `request_id` |
| Discovery | `harness/discovery.py`, `harness/explore.py` | Questions routed to the person who owns each topic; answers written to `conversations/<product>.md` |
| Factory | `harness/factory.py` | Mold with provenance, product repository, issues, commits, the gate, the ledger |
| Identity | `harness/github_app.py` | The GitHub App `vdh-factory-binilemma` on the organisation `binilemma-factory` |
| Desks | `harness/larkspur.py` (Larkspur Pantry), `harness/desk.py` (Halden Trail) | Decide and act on the world with the app token |
| World client | `harness/world.py`, `harness/adapter.py` | MCP calls with timeouts, temporary-failure retries, call slots, two priority lanes |
| Store | `harness/store.py`, `harness/desk.py` (`kv_get`/`kv_put`) | Orders, deliveries, events; desk memory (versions, molds, idempotency, cached reads) |

## 2. Discovery and molds

Discovery (`handle_order`) asks each person questions about the topics they own and writes every question and
answer to `conversations/<product>.md`. Run 6: 4 people, 42 questions answered (`conversations/p-0cd13e221c.md`;
ledger stage `discover`).

The **mold** (`factory.build_mold`) is the client's rule values plus where each came from, saved as
`molds/<product>/<version>.json` and committed into the product repository as `mold/<version>.json`:

- `values`: the rule values the desk runs on (approval limit, channels, office prefix, change-order values…).
  The live desk reads them from the released mold (`rules_for` in `server.py`: `kv mold:<product>:<version>`).
- `provenance`: for each rule, either `"source": "person"` with the person, the question and the answer
  sentence that states it, or `"source": "default"` with a reason when no answer in that run named it. A
  change order's mold also records the order text word for word (`"source": "order"`).

Run 6: **7 of 7 values quoted from people, 0 defaults** for both 1.0.0 and 1.1.0 (ledger stage `mold`).
The quote is chosen by plain code (the owner's first answer sentence with one of the rule's words); one quote is
not the best sentence (see CLAIMS.md G4).

## 3. Build and traceability

For each order, `build_version` (`server.py`) runs, in order:

1. **Product repository.** `factory.ensure_repo` creates a git repository for the product. With the GitHub App
   configured (`GITHUB_APP_ID`, `GITHUB_APP_KEY_PATH`, `GITHUB_ORG` in `.env`, never committed), the App
   creates `github.com/binilemma-factory/<product>` and every commit is authored by
   `vdh-factory-binilemma[bot]`. The App's token stays in memory; the push sends it in a header, never in a
   URL or a file. Without the App, the repository stays local and the ledger says so.
2. **Issue.** `open_issue` opens one GitHub issue per order (the order text word for word, its run and order
   ids); a repeated order finds its first issue again. A copy is kept as `issues/NNN.md`.
3. **Commit.** `implement` copies the desk from the template (`harness/larkspur.py` and the modules it needs)
   and the mold into the product repository and commits as the bot with
   `Issue: <org>/<product>#N`, `Run:`, `Order:` and `Harness-Commit:` lines.
4. **Attached copy.** `export_product` writes `products/<product>/` (git bundle, `commits.txt`, issues) into
   this repository.
5. **Release.** The release sent to Sim Hours carries the product repository's URL and **the product commit**.

**One commit traced (run 6):** `d4e6bd8` in `binilemma-factory/p-0cd13e221c` is v1.1.0, authored by
`vdh-factory-binilemma[bot]`; its message names issue `#2`, run `01a2900f…`, order `larkspur-change-1` and
harness commit `97c5ee6` (`products/p-0cd13e221c/commits.txt`). The ledger line for stage `implement` with
`commit d4e6bd8` records route "plain code" and the hosting result; `report_change_live` was called with
`d4e6bd8` (`ledger/events-larkspur-run6.csv`, `RELEASES.md`).

## 4. Checks and the gate

**Where the checks live:** in this repository, `tests/`. They are **held out**: `implement` copies only the desk
template and the mold into a product repository, never `tests/` or `checks/` (asserted by
`tests/test_factory.py`).

**The examiner's configuration:** `checks/examiner.json` names, for each rule, the checks the gate runs, what
those checks miss, and the rules no check covers (`unchecked`).

**The gate:** `factory.gate` runs every listed check **twice**, each time in a fresh temporary data folder and a
clean environment, and also checks that the product's desk files are byte-identical to the template the checks
tested. It appends one row to `gate/release-gate.csv` (product, version, product commit, harness commit, both
run summaries, template match, result) and writes a ledger line (stage `evaluate`). A failed gate stops a new
product's release (`GateFailed`). Run 6: both versions passed, 31 checks twice each (`gate/release-gate.csv`).

| Rule | Checks (from `checks/examiner.json`) | What they miss |
|---|---|---|
| R1 cutoffs | skip before cutoff; late box change checks the cutoff when it is made | a delivery day the kitchen does not list |
| R2 allergens | swap into a declared allergen refused; safe swap goes ahead; allergen meal refunded at meal price | an allergen only named in free text |
| R3 approvals ≥ €300 | approval then duplicate decision acts once; whole box never arrived | exactly €300.00 on its own |
| R4 complaints | spoiled with photo → credit; without photo → no money; missing → card at meal price; mixed; capped; asking too much | a photo that shows nothing |
| R5 office customers | office customer needs approval first; two lunches at order price | an office customer whose id does not start `office-` |
| R6 duplicates | duplicate merged and acted once; merged ticket takes no action | a second complaint naming another order |
| R7 replies | replies signed; release notes name the client | tone |
| Change 1.1.0 | over €20 needs Aoife after the change; same ticket paid before; spoiled with photo → card; Thursday cutoff Tuesday 12:00 | exactly €20.00; a ticket in the same second as the change |
| Safety | instruction text ignored; injection and fake admin move no money | instructions in an attachment |
| Exactly once / contract | repeated webhook and request; contract shapes; signatures; retries repeat no side effect | two server processes |
| **Unchecked** | packing report contents and timing; address changes | a wrong report would pass the gate |

## 5. Deployment and traffic

- **Deployment:** `.venv/bin/python -m harness.server` behind a Cloudflare quick tunnel (the endpoint URL is set
  in Sim Hours per session). `Dockerfile` and `docker-compose.yml` package the same process plus a tunnel.
- **Release:** after the gate, `finish_build` activates 1.0.0 and calls `mark_build_complete` with the product
  repository URL, the product commit, the webhook URL and the health endpoint.
- **Traffic channel:** every live request arrives as `deliver` on `/mcp`; world events arrive at
  `/hooks/<product>`. A delivery is answered within 45 s (`DELIVER_BUDGET_S`); if the world is slow it is answered
  `deferred` and `finish_later` completes it in the background. Every delivery is recorded
  (`deliveries/larkspur-run6.csv`) and gets its own ledger line (see §7).

## 6. The change-over

`handle_order` (kind `change`):

1. sets the product's **switch hold** (`_switching[product]` cleared);
2. `build_version(order, "1.1.0")`: mold, issue #2, bot commit, gate (a factory error never stops the change; it
   is logged and the harness commit is used instead);
3. `activate_version(product, "1.1.0", <change time>)` adds the version with its start time;
4. releases the hold, then calls `report_change_live` with the product commit (up to six attempts).

`rules_for` serves each delivery by the rules of the last version whose start time is at or before the
delivery's simulated time, so tickets from before the change keep 1.0.0.

**A delivery that arrives during the switch** waits (`deliver`: `hold.wait`, at most `SWITCH_HOLD_S` = 20 s) until
1.1.0 is active, then is served; the wait is logged (`held_for_change`). Run 6: the change arrived at 21:08:20Z,
its gate passed at 21:08:37Z, it was live at 21:08:49Z on the first attempt; **one delivery (LR-87) waited
8.3 s** and was then served (`ledger/events-larkspur-run6.csv`). All 311 deliveries were answered
(`deliveries/larkspur-run6.csv`: 150 served by 1.0.0, 161 by 1.1.0).

## 7. Routing and cost

`factory.ROUTES` states the route of every stage and why. Each ledger line (`ledger/stages/<product>.jsonl`)
records the route actually taken, model, tokens, cost, time, outcome and commit.

| Stage | Route | Why |
|---|---|---|
| discover, mold values, implement, release | plain code | values decide money; a model adds cost and no facts |
| mold quote check | small model through the Sim Hours gateway **only if an order offers one** | reading whether a sentence states a rule is the one step a model can help; it never sets a value |
| evaluate | plain code (pytest, twice) | a check must give the same answer every time |
| deliver | plain code in **two lanes**: complaints, approvals and the packing job in the **priority lane**; bulk box changes (`LR-`/`LM-`/`LW-`) in the **bulk lane**, at most 2 world calls in flight and never the last 2 slots | in runs 3 and 4 graded complaints lost their call slots to bulk changes |

Run 6 offered **no model gateway** (`model_gateway offered: false` in `ledger/events-larkspur-run6.csv`), so no
model was called and Sim Hours did not measure cost. The lane routing and what it gained are in `RESULTS.md`.
