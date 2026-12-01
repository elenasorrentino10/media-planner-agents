"""The "brain" of the agents, behind one small interface.

    next_action(role, system_prompt, task, transcript, tool_names) -> Action

`transcript` is the list of this agent's previous tool calls and their results in the
current turn. An Action is either a tool call or a final answer, always with a reason.
This is the same shape as a tool-use loop with a real LLM, so a real model could be
plugged in later (see README, "Future work"). This repo ships only FakeLLM.

FakeLLM is a deterministic, rule-based policy per role. It is NOT intelligent: the
rules are written by hand and listed in the README. Same inputs -> same actions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class Action:
    reason: str
    tool: str | None = None
    args: dict = field(default_factory=dict)
    final: dict | None = None


class LLM(Protocol):
    name: str

    def next_action(self, role: str, system_prompt: str, task: dict,
                    transcript: list[dict], tool_names: list[str]) -> Action: ...


def _calls(transcript: list[dict], tool: str) -> list[dict]:
    return [t for t in transcript if t["tool"] == tool]


def _last_ok(transcript: list[dict], tool: str, **match) -> dict | None:
    for t in reversed(transcript):
        if t["tool"] == tool and all(t["args"].get(k) == v for k, v in match.items()):
            return t["result"]
    return None


class FakeLLM:
    """Hand-written policies for planner, buyer and analyst."""

    name = "fake"

    # thresholds the analyst uses (declared in the README)
    MAX_LEFTOVER = 0.02
    MAX_CURVE_GAP = 0.15
    WHAT_IF_SCALES = (1.25, 1.5, 2.0, 3.0, 4.0)

    def __init__(self) -> None:
        self.calls = 0

    def next_action(self, role, system_prompt, task, transcript, tool_names) -> Action:
        self.calls += 1
        return getattr(self, f"_{role}")(task, transcript)

    # ------------------------------------------------------------------ planner
    def _planner(self, task: dict, tr: list[dict]) -> Action:
        inv = _last_ok(tr, "inventory_search")
        if inv is None:
            return Action("First look at what the publishers have on sale.", "inventory_search", {})
        limits = task.get("max_spend", {})
        cands = [p["publisher"] for p in inv["publishers"] if limits.get(p["publisher"], 1) > 0]
        known = set(task.get("fitted", []))  # curves fitted in earlier rounds are remembered
        for name in cands:
            if name not in known and _last_ok(tr, "fit_curve", publisher=name, curve="hill") is None:
                return Action(f"Fit a Hill curve on {name}'s past campaigns to know how its reach saturates.",
                              "fit_curve", {"publisher": name, "curve": "hill"})
        split = _last_ok(tr, "optimise_split")
        if split is None or "error" in split:
            why = "Split the budget where the next euro brings the most combined reach"
            if limits:
                why += f", respecting the analyst's limits {limits}"
            return Action(why + ".", "optimise_split",
                          {"budget": task["budget"], "publishers": cands, "curve": "hill", "max_spend": limits})
        alloc = split["allocation"]
        top = max(alloc, key=alloc.get)
        return Action(
            f"Plan ready: {top} gets the largest share ({alloc[top] / task['budget']:.0%}). "
            f"The Hill curves predict {split['predicted_reach']:.1%} person reach.",
            final={"allocation": alloc, "curve": "hill", "predicted_reach": split["predicted_reach"]})

    # -------------------------------------------------------------------- buyer
    def _buyer(self, task: dict, tr: list[dict]) -> Action:
        if task.get("has_bookings") and not _calls(tr, "release_all"):
            return Action("A new plan arrived: cancel the old bookings first.", "release_all", {})
        shortfalls = {}
        for name, spend in task["allocation"].items():
            if spend <= 0:
                continue
            booked = [t for t in _calls(tr, "book") if t["args"]["publisher"] == name]
            if booked and "error" not in booked[-1]["result"]:
                res = booked[-1]["result"]
                if res["cost"] < spend - 1:
                    shortfalls[name] = {"wanted": spend, "booked": round(res["cost"])}
                continue
            q = _last_ok(tr, "price_quote", publisher=name)
            if q is None:
                return Action(f"Ask {name} for a price on {spend:,.0f} euro.", "price_quote",
                              {"publisher": name, "spend": spend})
            if "error" in q:
                shortfalls[name] = {"wanted": spend, "booked": 0}
                continue
            want, avail = q["impressions_for_spend"], q["impressions_available"]
            imps = min(want, avail)
            if imps <= 0:
                shortfalls[name] = {"wanted": spend, "booked": 0}
                continue
            cpm = q["net_cpm"]
            if booked:  # the last booking was refused: read the price from the error
                m = re.search(r"\(([\d.]+)\)$", booked[-1]["result"]["error"])
                if not m or len(booked) >= 2:
                    shortfalls[name] = {"wanted": spend, "booked": 0}
                    continue
                cpm = float(m.group(1))
                imps = min(imps, int(spend / cpm * 1000))
                why = f"{name} refused the CPM: smaller volume, smaller discount. Book again at {cpm}."
            elif imps < want:
                why = (f"{name} only has {avail:,} impressions left (wanted {want:,}). "
                       f"Book what is available at {cpm} CPM.")
            else:
                why = f"Book {imps:,} impressions at {name} at the quoted net CPM {cpm}."
            return Action(why, "book", {"publisher": name, "impressions": imps, "cpm": cpm})
        spent = sum(t["result"]["cost"] for t in _calls(tr, "book") if "error" not in t["result"])
        if shortfalls:
            why = "Booked what was possible. Short on: " + ", ".join(
                f"{n} ({v['booked']:,} of {v['wanted']:,} euro)" for n, v in shortfalls.items()) + "."
        else:
            why = "Every line of the plan is booked."
        return Action(why, final={"spent": round(spent, 2), "shortfalls": shortfalls})

    # ------------------------------------------------------------------ analyst
    def _analyst(self, task: dict, tr: list[dict]) -> Action:
        brief = task["brief"]
        ev = _last_ok(tr, "evaluate_plan")
        if ev is None:
            return Action("Measure the booked plan with the ctv-planner-it reach model.", "evaluate_plan", {})
        if "error" in ev:
            return Action("Nothing could be measured.", final={"verdict": "stop", "checks": {}, "feedback": {},
                                                               "message": ev["error"]})
        pubs = [n for n, v in task["allocation"].items() if v > 0]
        sens = _last_ok(tr, "curve_sensitivity")
        if sens is None:
            return Action("Check if another saturation curve would have changed the split.",
                          "curve_sensitivity", {"budget": brief["budget"], "publishers": pubs})
        reach_ok = ev["person_reach"] >= brief["target_reach"]
        leftover_ok = ev["leftover_share"] <= self.MAX_LEFTOVER
        shares_ok = all(s <= brief["max_share"] + 0.005 for s in ev["shares"].values())
        sens_ok = sens["max_share_gap"] <= self.MAX_CURVE_GAP
        checks = {
            "reach_target": {"ok": reach_ok, "value": ev["person_reach"], "target": brief["target_reach"]},
            "budget_used": {"ok": leftover_ok, "leftover_share": ev["leftover_share"], "max": self.MAX_LEFTOVER},
            "max_share": {"ok": shares_ok, "max": brief["max_share"]},
            "curve_sensitivity": {"ok": sens_ok, "max_share_gap": sens["max_share_gap"], "max": self.MAX_CURVE_GAP,
                                  "warning_only": True},
        }
        warn = "" if sens_ok else (f" Warning: with another curve the split moves by up to "
                                   f"{sens['max_share_gap']:.0%} of the budget.")
        shortfalls = task.get("buyer_report", {}).get("shortfalls", {})
        if not leftover_ok and shortfalls:
            limits = {n: v["booked"] for n, v in shortfalls.items()}
            return Action(
                f"{ev['leftover_share']:.1%} of the budget is unspent because of sold-out inventory. "
                f"Ask the planner to cap {', '.join(limits)} at what was really bought and re-split the rest." + warn,
                final={"verdict": "revise", "checks": checks, "feedback": {"max_spend": limits}})
        if not reach_ok:
            done = {t["args"]["scale"]: t["result"] for t in _calls(tr, "what_if") if "error" not in t["result"]}
            hit = next((s for s in sorted(done) if done[s]["person_reach"] >= brief["target_reach"]), None)
            nxt = next((s for s in self.WHAT_IF_SCALES if s not in done), None)
            if hit is None and nxt is not None:
                return Action(f"Reach {ev['person_reach']:.1%} is below the {brief['target_reach']:.0%} target. "
                              f"How much bigger would the plan need to be? Try x{nxt}.", "what_if", {"scale": nxt})
            if hit is not None:
                msg = (f"The target is not reachable with this budget: reach is {ev['person_reach']:.1%}. "
                       f"About {done[hit]['budget_needed']:,} euro (x{hit}) would reach "
                       f"{done[hit]['person_reach']:.1%}, if the inventory exists.")
            else:
                msg = (f"The target is not reachable with this budget: reach is {ev['person_reach']:.1%}, "
                       f"and even x{max(done)} the budget stays below the target.")
            return Action(msg + warn, final={"verdict": "unreachable", "checks": checks, "feedback": {},
                                             "what_if": done})
        return Action(f"Plan accepted: reach {ev['person_reach']:.1%} (target {brief['target_reach']:.0%}), "
                      f"{ev['leftover_share']:.1%} of the budget unspent." + warn,
                      final={"verdict": "accept", "checks": checks, "feedback": {}})
