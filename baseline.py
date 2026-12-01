"""Baseline without agents: one pass, no feedback.

Same tools and same optimiser as the planner: fit Hill curves, split the budget,
book what is available (at the right price), measure. No second round.
This is the honest comparison: the agents' loop must earn its complexity.
"""

from __future__ import annotations

import data
import tools


def run(brief: data.Brief) -> dict:
    m = tools.Market(brief)
    names = [p.name for p in data.PUBLISHERS]
    alloc = tools.optimise_split(m, brief.budget, names, "hill")["allocation"]
    for name, spend in alloc.items():
        if spend <= 0:
            continue
        q = tools.price_quote(m, name, spend)
        imps = min(q["impressions_for_spend"], q["impressions_available"])
        if imps <= 0:
            continue
        cpm, _ = tools.net_cpm(data.BY_NAME[name], imps)
        imps = min(imps, int(spend / cpm * 1000))
        tools.book(m, name, imps, cpm)
    ev = tools.evaluate_plan(m)
    return {"allocation": alloc, "final_plan": tools._plain(ev),
            "meets_target": ev["person_reach"] >= brief.target_reach}
