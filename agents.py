"""Planner, buyer and analyst: one loop, three roles.

Each agent gets a task from the supervisor, then asks its LLM for the next action
until the LLM gives a final answer (or the step limit is hit). Every step is logged.
The system prompts are what a real LLM would read; the fake LLM ignores them, but
they document each role.
"""

from __future__ import annotations

import tools
from log import DecisionLog

SYSTEM_PROMPTS = {
    "planner": (
        "You are the media planner of a CTV campaign. Use the publishers' past campaigns to fit "
        "saturation curves and split the budget for the highest combined person reach. Respect the "
        "brief's maximum share per publisher and any spend limits from the analyst. Return the split."
    ),
    "buyer": (
        "You are the media buyer. For each line of the plan, ask for a price, then book the impressions. "
        "Never pay less than the quoted price and never book more than is available. Report what you "
        "could not buy."
    ),
    "analyst": (
        "You are the campaign analyst. Measure the booked plan, compare it with the brief's reach target, "
        "check the unspent budget and the maximum share, and check if another saturation curve would change "
        "the split. Decide: accept, revise (with limits for the planner) or unreachable."
    ),
}

MAX_STEPS = 30


class AgentError(RuntimeError):
    pass


def run_agent(role: str, llm, market: tools.Market, task: dict, log: DecisionLog, round_no: int) -> dict:
    """Run one agent turn and return its final answer."""
    transcript: list[dict] = []
    names = tools.ROLE_TOOLS[role]
    for _ in range(MAX_STEPS):
        act = llm.next_action(role, SYSTEM_PROMPTS[role], task, transcript, names)
        if act.final is not None:
            log.add(round_no, role, "final", reason=act.reason, result=act.final)
            return act.final
        result = tools.call(market, role, act.tool, act.args)
        transcript.append({"tool": act.tool, "args": act.args, "result": result})
        log.add(round_no, role, "tool", tool=act.tool, args=act.args, result=result, reason=act.reason)
    raise AgentError(f"{role} did not finish in {MAX_STEPS} steps")
