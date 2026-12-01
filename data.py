"""Invented market data: publishers, past campaigns ("history") and campaign briefs.

Everything here is made up with a fixed seed. Publisher names are letters (A-E).
CPMs, co-viewing, audience concentration and inventory are illustrative numbers,
not estimates of any real publisher.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from third_party import planner

SEED = 42
UNIVERSE_DEVICES = 10_000_000   # connected TVs (round illustrative number)
UNIVERSE_PERSONS = 20_000_000   # individuals in homes with a connected TV


@dataclass(frozen=True)
class PublisherInfo:
    name: str
    list_cpm: float            # euro per 1000 impressions, before discounts
    coviewing_base: float      # persons per impression (co-viewing factor)
    k: float                   # NBD shape: small k = audience concentrated on few homes
    inventory: int             # impressions on sale for the flight (indicative)


PUBLISHERS: list[PublisherInfo] = [
    PublisherInfo("Editore A", 28.0, 1.45, 1.0, 6_000_000),
    PublisherInfo("Editore B", 22.0, 1.30, 0.8, 5_000_000),
    PublisherInfo("Editore C", 35.0, 1.60, 1.5, 3_000_000),
    PublisherInfo("Editore D", 18.0, 1.20, 0.6, 7_000_000),
    PublisherInfo("Editore E", 31.0, 1.50, 1.2, 4_000_000),
]
BY_NAME = {p.name: p for p in PUBLISHERS}

# Volume discount on the list CPM: (minimum impressions, discount)
DISCOUNTS = [(4_000_000, 0.10), (2_000_000, 0.05)]


def coviewing_series(pub: PublisherInfo, seed: int = SEED) -> list[float]:
    """Six invented semesters of co-viewing around the publisher's base value."""
    rng = random.Random(f"{seed}-{pub.name}")
    return [round(max(1.0, pub.coviewing_base + rng.gauss(0, 0.04)), 3) for _ in range(6)]


def person_reach(pub: PublisherInfo, impressions: float, cap: int | None) -> float:
    """'True' person reach of one publisher, from the ctv-planner-it model (NBD)."""
    if impressions <= 0:
        return 0.0
    p = planner.Publisher(pub.name, impressions, pub.list_cpm, coviewing_series(pub), cap)
    r = planner.plan_publisher(p, UNIVERSE_DEVICES, UNIVERSE_PERSONS, model="nbd", k=pub.k)
    return r.person_reach


def history(pub: PublisherInfo, n: int = 30, cap: int = 4, seed: int = SEED) -> list[tuple[float, float]]:
    """Invented past campaigns: (spend in euro, measured person reach).

    Spend varies between 10% and 55% of the publisher's inventory value, so the
    curves are fitted on a limited range (as in real planning data). Measured
    reach = true NBD reach x 5% multiplicative noise.
    """
    rng = random.Random(f"hist-{seed}-{pub.name}")
    top = pub.inventory * pub.list_cpm / 1000
    out = []
    for _ in range(n):
        spend = rng.uniform(0.10, 0.55) * top
        imps = spend / pub.list_cpm * 1000
        reach = person_reach(pub, imps, cap) * rng.lognormvariate(0, 0.05)
        out.append((round(spend, 2), round(min(reach, 0.999), 5)))
    return out


@dataclass(frozen=True)
class Brief:
    id: str
    title: str
    budget: float                    # euro
    target_reach: float              # person reach share to reach (KPI)
    cap: int = 4                     # frequency cap per device, applied to every publisher
    max_share: float = 0.40          # no publisher may take more than this share of the budget
    inventory_shock: dict = field(default_factory=dict)  # publisher -> share of inventory really available
    note: str = ""


BRIEFS: list[Brief] = [
    Brief("base", "Base case: enough inventory, reachable KPI",
          budget=300_000, target_reach=0.52,
          note="Everything goes as planned."),
    Brief("inventory-shock", "Sold-out surprise: one publisher has less inventory than announced",
          budget=300_000, target_reach=0.52, inventory_shock={"Editore A": 0.20},
          note="At booking time Editore A only has 20% of the announced impressions."),
    Brief("ambitious", "Ambitious KPI: the target cannot be reached with this budget",
          budget=200_000, target_reach=0.70,
          note="The reach target is too high for the budget."),
]
BRIEF_BY_ID = {b.id: b for b in BRIEFS}
