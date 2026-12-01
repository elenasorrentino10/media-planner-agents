"""Decision log: every tool call, every final answer and every supervisor decision, in order."""

from __future__ import annotations

import json


class DecisionLog:
    def __init__(self) -> None:
        self.entries: list[dict] = []

    def add(self, round_no: int, agent: str, kind: str, *, tool: str | None = None,
            args: dict | None = None, result=None, reason: str = "") -> dict:
        e = {"step": len(self.entries) + 1, "round": round_no, "agent": agent, "kind": kind,
             "tool": tool, "args": args or {}, "result": result, "reason": reason}
        self.entries.append(e)
        return e

    def to_jsonl(self) -> str:
        return "\n".join(json.dumps(e, ensure_ascii=False, sort_keys=True) for e in self.entries) + "\n"

    def to_markdown(self) -> str:
        lines = ["| Step | Round | Agent | Action | Reason |", "|---:|---:|---|---|---|"]
        for e in self.entries:
            action = e["tool"] or e["kind"]
            if e["kind"] == "tool" and isinstance(e["result"], dict) and "error" in e["result"]:
                action += " ⚠ refused"
            reason = e["reason"].replace("|", "\\|")
            lines.append(f"| {e['step']} | {e['round']} | {e['agent']} | {action} | {reason} |")
        return "\n".join(lines) + "\n"
