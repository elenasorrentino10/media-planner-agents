import pytest

import data
import tools

NAMES = [p.name for p in data.PUBLISHERS]


def market(brief_id="base"):
    return tools.Market(data.BRIEF_BY_ID[brief_id])


def test_data_is_deterministic():
    pub = data.PUBLISHERS[0]
    assert data.history(pub) == data.history(pub)
    assert data.coviewing_series(pub) == data.coviewing_series(pub)
    assert all(v >= 1 for v in data.coviewing_series(pub))


def test_net_cpm_discount_tiers():
    pub = data.BY_NAME["Editore A"]
    assert tools.net_cpm(pub, 1_000_000) == (28.0, 0.0)
    assert tools.net_cpm(pub, 2_000_000)[1] == 0.05
    assert tools.net_cpm(pub, 4_000_000)[1] == 0.10


def test_fit_curve_is_good_on_observed_range():
    m = market()
    for n in NAMES:
        assert tools.fit_curve(m, n, "hill")["r2"] > 0.9


def test_split_adds_up_and_respects_limits():
    m = market()
    res = tools.optimise_split(m, 300_000, NAMES, "hill", max_spend={"Editore D": 50_000})
    alloc = res["allocation"]
    assert sum(alloc.values()) == 300_000
    assert alloc["Editore D"] <= 50_000
    assert all(v <= 0.40 * 300_000 + 1 for v in alloc.values())
    assert list(alloc) == NAMES


def test_split_refuses_budget_above_brief():
    m = market()
    with pytest.raises(tools.ToolError):
        tools.optimise_split(m, 400_000, NAMES, "hill")


def test_book_refuses_overspend():
    m = market("ambitious")  # budget 200k
    tools.book(m, "Editore D", 7_000_000, 16.2)          # 113,400 euro
    with pytest.raises(tools.ToolError, match="left"):
        tools.book(m, "Editore B", 5_000_000, 20.9)       # 104,500 euro: too much
    assert m.spent() <= m.brief.budget


def test_book_refuses_underpaying_and_overbooking():
    m = market("inventory-shock")  # Editore A has 20% of its inventory
    with pytest.raises(tools.ToolError, match="below the price"):
        tools.book(m, "Editore A", 1_000_000, 20.0)
    with pytest.raises(tools.ToolError, match="available"):
        tools.book(m, "Editore A", 2_000_000, 26.6)
    tools.book(m, "Editore A", 1_200_000, 28.0)
    with pytest.raises(tools.ToolError, match="already booked"):
        tools.book(m, "Editore A", 1, 28.0)


def test_role_permissions():
    m = market()
    assert "error" in tools.call(m, "planner", "book", {"publisher": "Editore A", "impressions": 1, "cpm": 99})
    assert "error" in tools.call(m, "buyer", "evaluate_plan", {})
    assert "error" in tools.call(m, "analyst", "nope", {})
    assert not m.bookings


def test_errors_come_back_as_results():
    m = market()
    out = tools.call(m, "buyer", "price_quote", {"publisher": "Editore Z", "spend": 10})
    assert "unknown publisher" in out["error"]
    out = tools.call(m, "buyer", "price_quote", {"publisher": "Editore A"})
    assert "bad arguments" in out["error"]


def test_evaluate_and_what_if():
    m = market()
    tools.book(m, "Editore B", 2_000_000, 20.9)
    ev = tools.evaluate_plan(m)
    assert 0 < ev["person_reach"] < 1
    assert ev["spent"] == pytest.approx(41_800)
    bigger = tools.what_if(m, 2.0)
    assert bigger["person_reach"] > ev["person_reach"]
    assert m.spent() == pytest.approx(41_800)  # what-if does not book anything


def test_every_tool_has_a_schema():
    for name, (fn, schema) in tools.TOOLS.items():
        assert schema["description"]
        assert schema["input_schema"]["type"] == "object"
        for role, names in tools.ROLE_TOOLS.items():
            assert set(names) <= set(tools.TOOLS)
