"""The supervisor: a loop written in code, not an LLM.

Round = planner -> buyer -> analyst. The analyst's verdict decides what happens next:
  accept       -> stop (ACCEPTED)
  revise       -> pass the analyst's limits to the planner, next round
  unreachable  -> stop (TARGET_NOT_REACHABLE), with the analyst's what-if
It also stops when the round limit is hit (MAX_ROUNDS) or the plan did not change
(NO_PROGRESS). Keeping the control flow in code makes every run bounded and auditable.
"""

from __future__ import annotations

from dataclasses import asdict

import tools
from agents import run_agent
from data import Brief
from log import DecisionLog

MAX_ROUNDS = 3


def run(brief: Brief, llm, max_rounds: int = MAX_ROUNDS) -> dict:
    market = tools.Market(brief)
    log = DecisionLog()
    brief_d = asdict(brief)
    limits: dict[str, float] = {}
    prev_alloc = None
    status, verdict = "MAX_ROUNDS", None
    log.add(0, "supervisor", "start", result=brief_d,
            reason=f"New brief '{brief.id}': {brief.budget:,.0f} euro, target {brief.target_reach:.0%} person reach.")
    for r in range(1, max_rounds + 1):
        plan = run_agent("planner", llm, market,
                         {"budget": brief.budget, "max_share": brief.max_share, "max_spend": dict(limits),
                          "fitted": sorted(n for n, c in market.fits if c == "hill")}, log, r)
        if plan["allocation"] == prev_alloc:
            status = "NO_PROGRESS"
            log.add(r, "supervisor", "stop", reason="The planner returned the same plan as before: stop.")
            break
        prev_alloc = plan["allocation"]
        log.add(r, "supervisor", "route", reason="Plan received: send it to the buyer.")
        report = run_agent("buyer", llm, market,
                           {"allocation": plan["allocation"], "has_bookings": bool(market.bookings)}, log, r)
        log.add(r, "supervisor", "route", reason="Bookings done: send them to the analyst.")
        verdict = run_agent("analyst", llm, market,
                            {"brief": brief_d, "allocation": plan["allocation"], "buyer_report": report}, log, r)
        v = verdict["verdict"]
        if v == "accept":
            status = "ACCEPTED"
            log.add(r, "supervisor", "stop", reason="The analyst accepted the plan: stop.")
            break
        if v == "unreachable":
            status = "TARGET_NOT_REACHABLE"
            log.add(r, "supervisor", "stop",
                    reason="The analyst says the target cannot be reached with this budget: stop and report.")
            break
        if v == "revise":
            limits.update(verdict["feedback"].get("max_spend", {}))
            if r < max_rounds:
                log.add(r, "supervisor", "route", result={"max_spend": dict(limits)},
                        reason="The analyst asked for a revision: back to the planner with the new limits.")
            else:
                log.add(r, "supervisor", "stop", reason=f"Round limit ({max_rounds}) reached: stop.")
            continue
        status = "STOPPED"
        log.add(r, "supervisor", "stop", reason="The analyst could not evaluate the plan: stop.")
        break
    final = tools.evaluate_plan(market) if market.bookings else None
    return {"brief": brief_d, "llm": llm.name, "status": status, "rounds": r,
            "final_plan": tools._plain(final), "verdict": verdict, "log": log.entries,
            "llm_calls": getattr(llm, "calls", None)}
