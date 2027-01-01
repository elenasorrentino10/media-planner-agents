# media-planner-agents

![status: v0.1 under review](https://img.shields.io/badge/status-v0.1%20under%20review-yellow)
![tests](https://github.com/elenasorrentino10/media-planner-agents/actions/workflows/tests.yml/badge.svg)
![license](https://img.shields.io/badge/license-MIT-blue)

> **Status: v0.1, under review.** Code, tests and docs are complete for this version; a final review of sources and assumptions is in progress.

**Turns a CTV campaign brief into a booked media plan.** A planner, a buyer and an analyst work under a supervisor written in code. Budget and inventory rules are enforced by the tools, not by prompts, and every decision lands in a log you can replay.

![Editore A sells out at booking: one pass leaves 9.6% of the budget unspent, the agents' second round brings it to 1.5% and reaches the 52% target](docs/inventory-shock.png)

*Generated from [`docs/runs/inventory-shock.json`](docs/runs/inventory-shock.json) by [`docs/make_figure.py`](docs/make_figure.py).*

**Live demo (decision log viewer):** https://elenasorrentino10.github.io/media-planner-agents/

**Free by design.** No API key and no paid service. The "LLM" behind the agents is a deterministic fake with hand-written rules. All data is invented (seed 42).

## Vocabulary

| Term | What it means here |
|---|---|
| **CTV** (connected TV) | TV watched through an internet-connected set, where ads are bought per impression like online ads. |
| **Impression** | One ad shown once on one device. |
| **CPM** | Cost per mille: the price of 1,000 impressions, in euro. The *net* CPM is the list CPM minus the volume discount. |
| **Person reach** | The share of the target population that sees the ad at least once. It is the KPI of every brief. |
| **Co-viewing factor** | Average number of people in front of the screen per impression. It turns device reach into person reach. |
| **Frequency cap** | The maximum number of times one device may see the ad (4 here). Impressions above the cap add cost but no reach. |
| **NBD model** | Negative binomial distribution: a classic model of how unevenly impressions fall on homes. A small shape `k` means a few heavy viewers get most of them. |
| **Sainsbury's formula** | Combined reach of several publishers assuming their audiences overlap at random: `1 − Π(1 − rᵢ)`. |
| **Hill curve** | An S-shaped saturation curve: reach grows fast with spend, then flattens. Fitted on past campaigns. |
| **Agent** | Here: a role (planner, buyer, analyst) that picks its next tool call in a loop until it returns a final answer. |
| **Tool** | A plain Python function with a JSON schema that an agent may call. Tools are where the business rules are enforced. |
| **Supervisor / orchestrator** | The code that routes work between agents and decides when a run stops. |
| **Baseline** | The same tools and optimiser run once, with no agents and no feedback loop. It is what the agents must beat to justify their cost. |

## What exists, what is partial, what is not claimed

| Part | Status | Note |
|---|---|---|
| Three-role agent loop with a supervisor in code | done | bounded: 3 rounds, 30 steps per agent, named stop status |
| Business rules enforced in tools (budget, inventory, price, role permissions) | done | covered by tests, including a deliberately misbehaving agent |
| Decision log (JSON lines, Markdown, web viewer) | done | the viewer replays saved runs |
| Comparison with a no-agent baseline | done | three hand-made briefs, one seed |
| Real language model behind the agents | out of scope for v0.1 | only a deterministic fake; the `next_action` interface is ready for an adapter |
| Real market data, real negotiation, pacing over weeks | out of scope | see [Limits](#limits-declared) |
| Live, interactive demo | planned | see [Future work](#future-work) |

No integration with any real ad server, DSP or publisher system exists or is implied.

## What a run looks like

This is the start of the `inventory-shock` run, taken from [`docs/results.md`](docs/results.md). Every line is a real step written by `python run.py`.

| Step | Round | Agent | Action | Reason |
|---:|---:|---|---|---|
| 8 | 1 | planner | optimise_split | Split the budget where the next euro brings the most combined reach. |
| 9 | 1 | planner | final | Plan ready: Editore D gets the largest share (37%). The Hill curves predict 53.8% person reach. |
| 12 | 1 | buyer | book ⚠ refused | Editore A only has 1,200,000 impressions left (wanted 2,344,022). Book what is available at 26.6 CPM. |
| 13 | 1 | buyer | book | Editore A refused the CPM: smaller volume, smaller discount. Book again at 28.0. |
| 26 | 1 | analyst | final | 9.6% of the budget is unspent because of sold-out inventory. Ask the planner to cap Editore A at what was really bought and re-split the rest. |
| 29 | 2 | planner | optimise_split | Split the budget where the next euro brings the most combined reach, respecting the analyst's limits {'Editore A': 33600}. |
| 47 | 2 | analyst | final | Plan accepted: reach 54.3% (target 52%), 1.5% of the budget unspent. |

The refusal at step 12, as the [viewer](https://elenasorrentino10.github.io/media-planner-agents/) shows it: the tool returns the reason, and the buyer corrects itself at step 13.

![Steps 11 to 13 of the inventory-shock run in the decision log viewer](docs/log-refused-booking.png)

## Results on the three invented briefs

From `python run.py`. The "baseline" uses the same tools and optimiser in one pass, with no feedback loop.

| Brief | Status | Rounds | Reach (agents) | Reach (baseline) | Target | Unspent (agents) | Unspent (baseline) |
|---|---|---:|---:|---:|---:|---:|---:|
| base | ACCEPTED | 1 | 55.2% | 55.2% | 52.0% | 0.0% | 0.0% |
| inventory-shock | ACCEPTED | 2 | 54.3% | 51.7% | 52.0% | 1.5% | 9.6% |
| ambitious | TARGET_NOT_REACHABLE | 1 | 43.0% | 43.0% | 70.0% | 0.0% | 0.0% |

How to read it:
- **When everything goes as planned, the agents add nothing.** In `base` and `ambitious` they produce exactly the baseline plan, because the planner uses the same optimiser.
- **The loop earns its keep when reality differs from the plan.** In `inventory-shock`, one publisher has much less inventory than announced. The baseline leaves 9.6% of the budget unspent and misses the target. The analyst sees the gap, the planner re-splits, and the second round reaches the target.
- **An unreachable target is reported, not hidden.** In `ambitious` the analyst runs "what if" checks and reports that about 600,000 € (three times the budget) would be needed, if the inventory exists.
- A plain script with a retry would also fix the inventory case. The point of this repo is the **architecture**: separate roles, rules enforced by tools, and a readable log. It is not a claim that agents plan better.

**Measurement conditions.**
- **Who measures.** "Reach" in the table is computed by the analyst's NBD model of the invented market, the same one used to generate the "true" data. It is not the planner's own forecast. The planner's Hill curves, fitted on noisy history, predict 53.8% for the `base` plan; the measured value is 55.2%. That 1.4-point gap is the model error of the fitted curves on this data.
- **One seed, no spread.** Everything is deterministic: data with seed 42, the optimiser with seed 0 and 6 starting points. Running again gives the same log (a test checks it), so there are no error bars to report. The flip side is that the numbers describe **one invented market and three briefs**, not an average over many.
- **Noise lives in the history, not in the results.** The past campaigns carry 5% multiplicative noise; that is what the planner has to fit through.
- **Same price rules for both.** Agents and baseline book at the same net CPMs and respect the same inventory, so the gap in `inventory-shock` (54.3% vs 51.7% reach, 1.5% vs 9.6% unspent) comes only from the second round.

## Emergent behaviour

No agent is told how to recover from sold-out inventory. The buyer only reports what it could book, the analyst only checks the gap and sets a spend limit, and the planner only re-splits within the limits it receives. The recovery in `inventory-shock` (from 9.6% to 1.5% unspent, target reached in round 2) comes from that loop, not from any single role.

**Limit:** the agents follow deterministic rules, so this is coordination by design rather than surprising emergence. A plain script with a retry would reach the same plan. The interesting question, for a real LLM, is whether the loop stays stable.

## How it works

```
brief ──► supervisor (a loop in code, max 3 rounds)
            │
            ├─► planner  : inventory_search, fit_curve, optimise_split   ──► split of the budget
            ├─► buyer    : price_quote, book, release_all                 ──► bookings
            └─► analyst  : evaluate_plan, curve_sensitivity, what_if      ──► accept / revise / unreachable
                              │
                              └── "revise" sends spend limits back to the planner
```

1. **Invented market** (`data.py`). Five publishers, "Editore A" to "Editore E", with a list CPM, a co-viewing factor, an audience concentration (NBD shape `k`) and an inventory. A volume discount table (−5% from 2M impressions, −10% from 4M). Thirty invented past campaigns per publisher: spend, plus "measured" person reach (the true model plus 5% noise).
2. **Tools** (`tools.py`). Plain Python, the same for any LLM. Each one has a JSON schema.
   - **The rules live here.** `book` refuses a booking that would exceed the budget or the real inventory, or that pays less than the price. An agent can make a bad choice, but it cannot break a rule.
   - The supervisor also checks which tools each role may use.
3. **Planner.** It fits a Hill curve to each publisher's past campaigns. Then it splits the budget with the optimiser of [response-curve-sensitivity](https://github.com/elenasorrentino10/response-curve-sensitivity): it maximises combined reach with Sainsbury's formula. It also respects a maximum share per publisher (40%) and any limits set by the analyst.
4. **Buyer.** It asks for a price, then books. When a publisher has less inventory, the smaller volume loses its discount, so the booking is refused. The buyer reads the price in the error and books again.
5. **Analyst.** It measures the booked plan with the reach model of [ctv-planner-it](https://github.com/elenasorrentino10/ctv-planner-it): NBD reach, frequency cap per device, co-viewing, Sainsbury duplication. Then it checks four things:
   - the reach target;
   - the unspent budget (2% at most);
   - the maximum share per publisher;
   - whether a log or exponential curve would have moved the split by more than 15 points. This last check is only a warning.
6. **Supervisor** (`supervisor.py`). The control flow is code, not an LLM. Every run is bounded (3 rounds, 30 steps per agent) and stops with a named status.
7. **Log** (`log.py`). Every step records the round, the agent, the tool, its input, its result and the reason. It is saved as JSON lines and as Markdown, and shown by the viewer in `docs/`.

### The "LLM" interface

Every agent asks its LLM for the next action:

```python
llm.next_action(role, system_prompt, task, transcript, tool_names) -> Action(reason, tool, args | final)
```

This is the same shape as a tool-use loop with a real model. `FakeLLM` (`llm.py`) answers with hand-written rules for each role. For example, the planner fits a curve for every publisher, then optimises. The analyst asks for a revision when more than 2% of the budget is unspent and the buyer reported a shortfall. The system prompts in `agents.py` are what a real model would read; the fake ignores them.

The code that reuses the other two repos is in `third_party/`: unchanged copies at fixed commits (see [`third_party/README.md`](third_party/README.md)).

## Trade-offs

| Choice | What it buys | What it costs |
|---|---|---|
| Deterministic fake LLM | free, reproducible runs; tests can check exact logs | says nothing about how a real model would decide |
| Control flow in code, not decided by an LLM | every run is bounded and auditable | less flexible: a new kind of situation needs new code |
| Rules inside tools, not in prompts | an agent cannot break them, whatever it decides | the tool layer gets bigger and must be kept in step with the rules |
| Three separate roles | each role has few tools and a clear job; failures are easy to locate | more steps and more log than one agent or one script |
| Reuse of two earlier repos as frozen copies | the reach model and optimiser are already tested | fixes upstream do not arrive until the copies are updated by hand |

<details>
<summary><b>Why these design choices (deeper dive)</b></summary>

- **Orchestrator-workers with a code supervisor.** It follows the pattern described in Anthropic's *Building effective agents*: keep the control flow simple and in code, and give the model only the decisions that need judgement. In production this is what makes an agent system debuggable: you can replay a run and see exactly which step failed.
- **Guardrails in the tool layer.** A prompt that says "never exceed the budget" is a request; a tool that refuses the booking is a guarantee. The test with a misbehaving agent exists to prove that point.
- **Errors returned as results.** When `book` refuses, the agent reads the reason (including the right price) and can correct itself. This is the standard way to let a tool-use loop recover without crashing.
- **A baseline that uses the same optimiser.** Comparing agents with a weak baseline would inflate their value. Using the same tools isolates the one thing the agents add: the feedback loop.
- **Hill for planning, NBD for measuring.** The planner only sees past campaigns, as a real planner would; the analyst measures with the structural model. Keeping the two apart makes model error visible instead of hiding it.
- **A fake LLM behind a real interface.** `next_action` has the shape of a real tool-use call, so swapping in a model changes one class, not the architecture. The cost of that swap (non-determinism, API spend, the need for evaluation over many runs) is exactly what v0.1 avoids.
</details>

## Limits (declared)

- **The fake LLM is not intelligent.** Its rules were written by hand, and its "reasons" are templates. The repo shows the architecture and the guardrails, not the quality of a language model's decisions.
- **No real LLM, by choice.** This keeps the project free. Nothing here has been tested with a real model.
- **Invented data only.** Publishers, prices, inventory, discounts and past campaigns are made up. They are not estimates of any real publisher or market.
- **Simplified media model.** Reach comes from the NBD model of ctv-planner-it. The cap applies per device. Sainsbury's formula assumes independent audiences, which tends to overestimate combined reach. There is one flight, with no weekly pacing, adstock or seasonality.
- **No real negotiation.** Prices come from a fixed table. "Negotiation" means reading a refusal and paying the right price.
- **The planner always uses Hill curves.** The analyst only warns when another curve would change the split. In these three runs the largest gap is 9 points, below the 15-point threshold.
- **Three hand-made briefs.** They were chosen to show three different endings. They are not a benchmark.

## Run it

```bash
pip install -r requirements.txt     # numpy, scipy, pytest
python run.py                        # runs the 3 briefs, rewrites docs/ (viewer data, logs, results.md)
python run.py --brief inventory-shock --print-log
python -m pytest -q                  # 21 tests
```

To see the viewer locally, open `docs/index.html` in a browser. The data is in `docs/runs.js`, so it works without a server.

## Future work

- **Live interface.** Today the page replays saved runs. The options to evaluate:
  - **Pyodide / PyScript:** the same Python, numpy and scipy run in the browser. The demo would stay free and always on, on GitHub Pages.
  - **Streamlit:** free on Community Cloud, but it needs one more account and the app sleeps when nobody uses it.
  - **Gradio** on Hugging Face Spaces: similar trade-offs to Streamlit.
- **Optional real-LLM adapter** behind the same `next_action` interface. It would be off by default, and anyone using it would pay for their own API calls.
- **A richer market:** weekly pacing, more channels (online video, social), real trade-offs between CPM and audience quality, and a negotiation step.
- **Robust planning:** let the planner use the minimax-regret split of response-curve-sensitivity when the analyst flags curve sensitivity.

## Sources

- FCP-Asso TV, *Il calcolo del co-viewing* (methodological note, January 2025, fcponline.it). It is the public definition of the co-viewing factor used by ctv-planner-it.
- Sainsbury's formula for combined reach under independence, and the NBD exposure model (Goodhardt, Ehrenberg and Chatfield, "The Dirichlet: a comprehensive model of buying behaviour", *JRSS A*, 1984; Ehrenberg, *Repeat-Buying*, 1988).
- Hill-type saturation curves as used in open-source media mix modelling, for example Meta's Robyn (github.com/facebookexperimental/Robyn).
- Anthropic, *Building effective agents* (December 2024). It describes the orchestrator-workers pattern, and the advice to keep control flow simple and in code.
- [ctv-planner-it](https://github.com/elenasorrentino10/ctv-planner-it) and [response-curve-sensitivity](https://github.com/elenasorrentino10/response-curve-sensitivity), both by the same author and under the MIT license.

No internal or confidential material from any company was used. All numbers are invented.

## How to cite

If you reuse the code, the architecture or the decision log (for a talk, a report or a paper), please cite this repository. GitHub's **"Cite this repository"** button (from [`CITATION.cff`](CITATION.cff)) gives APA and BibTeX; the plain form is:

> Sorrentino, E. (2026). *media-planner-agents* (Version 0.1.0) [Computer software]. https://github.com/elenasorrentino10/media-planner-agents

```bibtex
@software{sorrentino_media_planner_agents_2026,
  author  = {Sorrentino, Elena},
  title   = {media-planner-agents: a multi-agent CTV media planner (planner, buyer, analyst) with a code supervisor, rules enforced in tools and a readable decision log},
  year    = {2026},
  version = {0.1.0},
  url     = {https://github.com/elenasorrentino10/media-planner-agents}
}
```

The MIT licence already requires attribution: keep the copyright and licence notice when you reuse the code.

## License

MIT, see [LICENSE](LICENSE).
