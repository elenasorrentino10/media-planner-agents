import json

import pytest

import baseline
import data
import run
import supervisor
import tools
from llm import Action, FakeLLM


@pytest.fixture(scope="module")
def runs():
    return {b.id: supervisor.run(b, FakeLLM()) for b in data.BRIEFS}


def test_statuses(runs):
    assert runs["base"]["status"] == "ACCEPTED"
    assert runs["inventory-shock"]["status"] == "ACCEPTED"
    assert runs["inventory-shock"]["rounds"] == 2
    assert runs["ambitious"]["status"] == "TARGET_NOT_REACHABLE"


def test_budget_never_exceeded(runs):
    for r in runs.values():
        assert r["final_plan"]["spent"] <= r["brief"]["budget"] + tools.BUDGET_TOLERANCE
        for e in r["log"]:
            if e["tool"] == "book" and "budget_left" in e["result"]:
                assert e["result"]["budget_left"] >= -tools.BUDGET_TOLERANCE


def test_log_is_complete(runs):
    for r in runs.values():
        log = r["log"]
        assert [e["step"] for e in log] == list(range(1, len(log) + 1))
        assert log[0]["agent"] == "supervisor" and log[-1]["agent"] == "supervisor"
        assert all(e["reason"] for e in log)
        assert {"planner", "buyer", "analyst"} <= {e["agent"] for e in log}
        json.dumps(r)  # everything is JSON


def test_same_brief_same_log(runs):
    again = supervisor.run(data.BRIEF_BY_ID["inventory-shock"], FakeLLM())
    assert json.dumps(again["log"], sort_keys=True) == json.dumps(runs["inventory-shock"]["log"], sort_keys=True)


def test_shock_buyer_recovers_from_refusal(runs):
    log = runs["inventory-shock"]["log"]
    refused = [e for e in log if e["tool"] == "book" and "error" in e["result"]]
    assert refused, "the buyer should hit the lost-discount refusal once"
    assert any(e["tool"] == "release_all" for e in log)


def test_agents_beat_baseline_only_where_feedback_matters(runs):
    for bid, r in runs.items():
        bl = baseline.run(data.BRIEF_BY_ID[bid])
        if bid == "inventory-shock":
            assert r["final_plan"]["person_reach"] > bl["final_plan"]["person_reach"]
            assert r["final_plan"]["leftover_share"] < bl["final_plan"]["leftover_share"]
        else:  # one round: same tools, same plan
            assert r["final_plan"]["person_reach"] == pytest.approx(bl["final_plan"]["person_reach"])


def test_ambitious_reports_what_if(runs):
    v = runs["ambitious"]["verdict"]
    assert v["what_if"]
    best = max(v["what_if"].values(), key=lambda x: x["person_reach"])
    assert best["person_reach"] >= data.BRIEF_BY_ID["ambitious"].target_reach


class GreedyLLM(FakeLLM):
    """A misbehaving buyer: tries to book the whole inventory of every publisher."""

    def _buyer(self, task, tr):
        done = {t["args"]["publisher"] for t in tr if t["tool"] == "book"}
        for p in data.PUBLISHERS:
            if p.name not in done:
                return Action("grab everything", "book", {"publisher": p.name, "impressions": p.inventory,
                                                          "cpm": p.list_cpm * 0.9})
        return Action("done", final={"spent": 0, "shortfalls": {}})


def test_rules_hold_against_a_misbehaving_agent():
    r = supervisor.run(data.BRIEF_BY_ID["base"], GreedyLLM(), max_rounds=1)
    assert r["final_plan"]["spent"] <= 300_000 + tools.BUDGET_TOLERANCE
    refused = [e for e in r["log"] if e["tool"] == "book" and "error" in e["result"]]
    assert refused


class LoopingLLM(FakeLLM):
    def _planner(self, task, tr):
        return Action("thinking forever", "inventory_search", {})


def test_agent_step_limit():
    from agents import AgentError
    with pytest.raises(AgentError):
        supervisor.run(data.BRIEF_BY_ID["base"], LoopingLLM())


def test_written_docs_match_a_fresh_run(tmp_path, monkeypatch, runs):
    monkeypatch.setattr(run, "DOCS", tmp_path)
    res = [dict(runs[b.id], baseline=baseline.run(b)) for b in data.BRIEFS]
    run.write_docs(res)
    assert (tmp_path / "runs.js").read_text(encoding="utf-8").startswith("// generated")
    md = (tmp_path / "results.md").read_text(encoding="utf-8")
    assert "inventory-shock" in md and "| Step |" in md
    lines = (tmp_path / "runs" / "base.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(runs["base"]["log"])
