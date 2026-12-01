"""The tools the agents can call. Plain, deterministic Python.

The same tools would be offered to a real LLM (each has a JSON schema), but in this
repo they are only called by the fake LLM. Hard rules live here, not in the agents:
`book` refuses anything that would exceed the budget or the real inventory, or that
pays less than the quoted price. An agent can make a bad choice; it cannot break a rule.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

import data
from third_party import curves, optimizer, planner

BUDGET_TOLERANCE = 1.0  # euro, for rounding


class ToolError(Exception):
    """A tool refused the call. The message goes back to the agent."""


@dataclass
class Booking:
    publisher: str
    impressions: int
    cpm: float

    @property
    def cost(self) -> float:
        return self.impressions / 1000 * self.cpm


@dataclass
class Market:
    """State of one run: the brief, the real inventory, the bookings and the fitted curves."""
    brief: data.Brief
    bookings: dict[str, Booking] = field(default_factory=dict)
    fits: dict[tuple[str, str], curves.Fit] = field(default_factory=dict)

    # --- helpers -----------------------------------------------------------
    def real_inventory(self, name: str) -> int:
        pub = data.BY_NAME[name]
        return int(pub.inventory * self.brief.inventory_shock.get(name, 1.0))

    def spent(self) -> float:
        return sum(b.cost for b in self.bookings.values())

    def fit(self, name: str, curve: str) -> curves.Fit:
        key = (name, curve)
        if key not in self.fits:
            hist = data.history(data.BY_NAME[name], cap=self.brief.cap)
            x, y = zip(*hist)
            self.fits[key] = curves.fit_curve(curve, x, y)
        return self.fits[key]


def _check_publisher(name: str) -> data.PublisherInfo:
    if name not in data.BY_NAME:
        raise ToolError(f"unknown publisher: {name!r}")
    return data.BY_NAME[name]


def net_cpm(pub: data.PublisherInfo, impressions: float) -> tuple[float, float]:
    """(net CPM, discount) for a number of impressions, from the volume discount table."""
    disc = next((d for threshold, d in data.DISCOUNTS if impressions >= threshold), 0.0)
    return round(pub.list_cpm * (1 - disc), 4), disc


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

def inventory_search(m: Market) -> dict:
    """Indicative offer of every publisher (what the sales houses announce)."""
    rows = []
    for p in data.PUBLISHERS:
        rows.append({
            "publisher": p.name,
            "list_cpm": p.list_cpm,
            "coviewing": round(planner.coviewing_current(data.coviewing_series(p)), 3),
            "indicative_impressions": p.inventory,
            "indicative_value": round(p.inventory * p.list_cpm / 1000),
        })
    return {"publishers": rows, "discounts": [{"from_impressions": t, "discount": d} for t, d in data.DISCOUNTS]}


def fit_curve(m: Market, publisher: str, curve: str = "hill") -> dict:
    """Fit a saturation curve (hill, log, exp) to the publisher's past campaigns."""
    _check_publisher(publisher)
    if curve not in curves.CURVES:
        raise ToolError(f"curve must be one of {curves.CURVES}")
    f = m.fit(publisher, curve)
    hist = data.history(data.BY_NAME[publisher], cap=m.brief.cap)
    xs = [h[0] for h in hist]
    return {"publisher": publisher, "curve": curve, "params": [round(v, 6) for v in f.params],
            "r2": round(f.r2, 4), "observed_spend": [round(min(xs)), round(max(xs))]}


def _limits(m: Market, names: list[str], budget: float, max_share: float, max_spend: dict) -> dict[str, float]:
    out = {}
    for n in names:
        pub = data.BY_NAME[n]
        lim = min(max_share * budget, pub.inventory * pub.list_cpm / 1000)
        if n in max_spend:
            lim = min(lim, float(max_spend[n]))
        out[n] = max(lim, 0.0)
    return out


def split_with_limits(m: Market, curve: str, names: list[str], budget: float,
                      limits: dict[str, float]) -> dict[str, float]:
    """Optimise the split with the response-curve-sensitivity optimiser, then enforce
    per-publisher limits: any publisher over its limit is fixed at the limit and the
    rest of the budget is optimised again over the others."""
    fixed: dict[str, float] = {}
    free = [n for n in names if limits[n] > 0]
    remaining = budget
    while free and remaining > 0:
        resp = [m.fit(n, curve) for n in free]
        x = optimizer.optimise(resp, remaining, n_starts=6, seed=0)
        over = [n for n, v in zip(free, x) if v > limits[n] + 1e-6]
        if not over:
            fixed.update({n: float(v) for n, v in zip(free, x)})
            remaining = 0
            break
        for n in over:
            fixed[n] = limits[n]
            remaining -= limits[n]
        free = [n for n in free if n not in over]
    out = {n: round(fixed.get(n, 0.0)) for n in names}
    diff = round(budget) - sum(out.values())      # rounding: make the split add up exactly
    if diff and out:
        top = max(out, key=out.get)
        out[top] += diff
    return out


def optimise_split(m: Market, budget: float, publishers: list[str], curve: str = "hill",
                   max_share: float | None = None, max_spend: dict | None = None) -> dict:
    """Split `budget` across `publishers` to maximise combined reach (Sainsbury),
    using the fitted curves, with a max share per publisher and optional spend limits."""
    if budget <= 0:
        raise ToolError("budget must be > 0")
    if budget > m.brief.budget + BUDGET_TOLERANCE:
        raise ToolError(f"budget {budget:.0f} is above the brief budget {m.brief.budget:.0f}")
    for p in publishers:
        _check_publisher(p)
    max_share = m.brief.max_share if max_share is None else max_share
    limits = _limits(m, publishers, budget, max_share, max_spend or {})
    if sum(limits.values()) < budget - BUDGET_TOLERANCE:
        raise ToolError("the limits leave part of the budget unallocatable")
    alloc = split_with_limits(m, curve, publishers, budget, limits)
    pred = optimizer.combined([m.fit(n, curve) for n in publishers], [alloc[n] for n in publishers])
    return {"curve": curve, "allocation": alloc, "predicted_reach": round(pred, 4),
            "limits": {k: round(v) for k, v in limits.items()}}


def price_quote(m: Market, publisher: str, spend: float) -> dict:
    """Net CPM and impressions for a spend, plus the impressions really available now."""
    pub = _check_publisher(publisher)
    if spend <= 0:
        raise ToolError("spend must be > 0")
    imps_list = spend / pub.list_cpm * 1000
    cpm, disc = net_cpm(pub, imps_list)
    imps = int(spend / cpm * 1000)
    booked = m.bookings[publisher].impressions if publisher in m.bookings else 0
    avail = max(m.real_inventory(publisher) - booked, 0)
    return {"publisher": publisher, "net_cpm": cpm, "discount": disc,
            "impressions_for_spend": imps, "impressions_available": avail}


def book(m: Market, publisher: str, impressions: int, cpm: float) -> dict:
    """Book impressions at a CPM. Refuses if it breaks the budget, the inventory or the price."""
    pub = _check_publisher(publisher)
    impressions = int(impressions)
    if impressions <= 0:
        raise ToolError("impressions must be > 0")
    if publisher in m.bookings:
        raise ToolError(f"{publisher} is already booked; release first")
    floor, _ = net_cpm(pub, impressions)
    if cpm + 1e-9 < floor:
        raise ToolError(f"CPM {cpm} is below the price for {impressions} impressions ({floor})")
    if impressions > m.real_inventory(publisher):
        raise ToolError(f"only {m.real_inventory(publisher)} impressions available at {publisher}")
    cost = impressions / 1000 * cpm
    if m.spent() + cost > m.brief.budget + BUDGET_TOLERANCE:
        raise ToolError(f"booking costs {cost:.0f} but only {m.brief.budget - m.spent():.0f} is left")
    m.bookings[publisher] = Booking(publisher, impressions, cpm)
    return {"booked": publisher, "impressions": impressions, "cpm": cpm, "cost": round(cost, 2),
            "budget_left": round(m.brief.budget - m.spent(), 2)}


def release_all(m: Market) -> dict:
    """Cancel every booking (used before booking a revised plan)."""
    n = len(m.bookings)
    m.bookings.clear()
    return {"released": n, "budget_left": m.brief.budget}


def _evaluate(m: Market, bookings: list[Booking]) -> dict:
    cap = m.brief.cap
    rows, reaches = [], []
    for b in bookings:
        pub = data.BY_NAME[b.publisher]
        if b.impressions / data.UNIVERSE_DEVICES >= cap:
            raise ToolError(f"{b.publisher}: impressions per device >= cap {cap}")
        p = planner.Publisher(b.publisher, b.impressions, b.cpm, data.coviewing_series(pub), cap)
        r = planner.plan_publisher(p, data.UNIVERSE_DEVICES, data.UNIVERSE_PERSONS, model="nbd", k=pub.k)
        reaches.append(r.person_reach)
        rows.append({"publisher": b.publisher, "impressions": b.impressions, "cost": round(r.cost, 2),
                     "cpm": round(r.cpm, 2), "cpmc": round(r.cpmc, 2),
                     "person_reach": round(r.person_reach, 4),
                     "person_frequency": round(r.person_frequency, 2)})
    spent = sum(b.cost for b in bookings)
    contacts = sum(r["impressions"] * planner.coviewing_current(data.coviewing_series(data.BY_NAME[r["publisher"]]))
                   for r in rows)
    reach = planner.combined_reach(reaches) if reaches else 0.0
    return {"publishers": rows, "person_reach": round(reach, 4),
            "person_frequency": round(contacts / data.UNIVERSE_PERSONS / reach, 2) if reach else 0.0,
            "spent": round(spent, 2), "leftover": round(m.brief.budget - spent, 2),
            "leftover_share": round((m.brief.budget - spent) / m.brief.budget, 4),
            "shares": {b.publisher: round(b.cost / m.brief.budget, 4) for b in bookings}}


def evaluate_plan(m: Market) -> dict:
    """Measure the booked plan with the ctv-planner-it model (NBD reach, Sainsbury duplication)."""
    if not m.bookings:
        raise ToolError("nothing is booked")
    return _evaluate(m, list(m.bookings.values()))


def what_if(m: Market, scale: float) -> dict:
    """Reach if every booking were `scale` times bigger (ignores inventory and budget)."""
    if not m.bookings:
        raise ToolError("nothing is booked")
    if scale <= 0:
        raise ToolError("scale must be > 0")
    scaled = [Booking(b.publisher, int(b.impressions * scale), b.cpm) for b in m.bookings.values()]
    ev = _evaluate(m, scaled)
    return {"scale": scale, "budget_needed": round(m.spent() * scale), "person_reach": ev["person_reach"]}


def curve_sensitivity(m: Market, budget: float, publishers: list[str]) -> dict:
    """Would the split change if the planner had used another saturation curve?

    Uses response-curve-sensitivity: same history, three curves, three optimal splits.
    Reports the largest difference in budget share between any two curves.
    """
    limits = _limits(m, publishers, budget, m.brief.max_share, {})
    splits = {c: split_with_limits(m, c, publishers, budget, limits) for c in curves.CURVES}
    shares = {c: {n: v / budget for n, v in s.items()} for c, s in splits.items()}
    gap = max(abs(shares[a][n] - shares[b][n]) for a in curves.CURVES for b in curves.CURVES for n in publishers)
    return {"splits": splits, "max_share_gap": round(float(gap), 4)}


# ---------------------------------------------------------------------------
# Registry: name -> (function, JSON schema). Schemas are what a real LLM would see.
# ---------------------------------------------------------------------------

def _schema(desc: str, props: dict, required: list[str]) -> dict:
    return {"description": desc, "input_schema": {"type": "object", "properties": props,
                                                   "required": required, "additionalProperties": False}}


_PUB = {"type": "string", "description": "publisher name, e.g. 'Editore A'"}
_PUBS = {"type": "array", "items": {"type": "string"}}
_CURVE = {"type": "string", "enum": list(curves.CURVES)}

TOOLS = {
    "inventory_search": (inventory_search, _schema(inventory_search.__doc__, {}, [])),
    "fit_curve": (fit_curve, _schema(fit_curve.__doc__, {"publisher": _PUB, "curve": _CURVE}, ["publisher", "curve"])),
    "optimise_split": (optimise_split, _schema(optimise_split.__doc__, {
        "budget": {"type": "number"}, "publishers": _PUBS, "curve": _CURVE,
        "max_share": {"type": "number"}, "max_spend": {"type": "object"}}, ["budget", "publishers", "curve"])),
    "price_quote": (price_quote, _schema(price_quote.__doc__, {"publisher": _PUB, "spend": {"type": "number"}},
                                         ["publisher", "spend"])),
    "book": (book, _schema(book.__doc__, {"publisher": _PUB, "impressions": {"type": "integer"},
                                          "cpm": {"type": "number"}}, ["publisher", "impressions", "cpm"])),
    "release_all": (release_all, _schema(release_all.__doc__, {}, [])),
    "evaluate_plan": (evaluate_plan, _schema(evaluate_plan.__doc__, {}, [])),
    "what_if": (what_if, _schema(what_if.__doc__, {"scale": {"type": "number"}}, ["scale"])),
    "curve_sensitivity": (curve_sensitivity, _schema(curve_sensitivity.__doc__, {
        "budget": {"type": "number"}, "publishers": _PUBS}, ["budget", "publishers"])),
}

# Which agent may use which tool (the supervisor enforces it).
ROLE_TOOLS = {
    "planner": ["inventory_search", "fit_curve", "optimise_split"],
    "buyer": ["price_quote", "book", "release_all"],
    "analyst": ["evaluate_plan", "curve_sensitivity", "what_if"],
}


def call(m: Market, role: str, name: str, args: dict) -> dict:
    """Run a tool for an agent. Errors come back as {'error': ...}, as a real tool result would."""
    if name not in TOOLS:
        return {"error": f"unknown tool {name!r}"}
    if name not in ROLE_TOOLS[role]:
        return {"error": f"the {role} may not use {name!r}"}
    fn, _ = TOOLS[name]
    try:
        out = fn(m, **args)
    except ToolError as exc:
        return {"error": str(exc)}
    except TypeError as exc:
        return {"error": f"bad arguments: {exc}"}
    return _plain(out)


def _plain(x):
    """Make results JSON-friendly (numpy floats -> float)."""
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, np.generic):
        return x.item()
    return x
