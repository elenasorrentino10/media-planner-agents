"""Split a weekly budget across channels to maximise combined reach.

Combined reach uses Sainsbury's formula (independent channels), as in ctv-planner-it:
    R = 1 - prod(1 - r_i(x_i)),  with  sum(x_i) = budget,  x_i >= 0.
Channel reach is clipped to [0, 1] (the log curve has no ceiling).

The Hill curve can be S-shaped, so the problem is not always concave: we use SLSQP
from many starting points and keep the best result.
"""

from __future__ import annotations

from typing import Callable, Sequence

import numpy as np
from scipy.optimize import minimize

Response = Callable[[np.ndarray], np.ndarray]


def combined(responses: Sequence[Response], x) -> float:
    """Combined reach share of a plan `x` (euros per channel)."""
    r = np.array([float(np.clip(f(np.array([xi]))[0], 0, 1)) for f, xi in zip(responses, x)])
    return float(1 - np.prod(1 - r))


def _starts(n: int, n_starts: int, seed: int) -> list[np.ndarray]:
    rng = np.random.default_rng(seed)
    starts = [np.full(n, 1 / n)] + [np.eye(n)[i] * 0.97 + 0.01 for i in range(n)]
    starts += [rng.dirichlet(np.ones(n)) for _ in range(n_starts)]
    return starts


def _normalise(z: np.ndarray) -> np.ndarray:
    z = np.clip(z, 0, None)
    return z / z.sum() if z.sum() > 0 else np.full(len(z), 1 / len(z))


def optimise(responses: Sequence[Response], budget: float, n_starts: int = 12, seed: int = 0) -> np.ndarray:
    """Best split of `budget` (euros) across channels. Works on budget shares for stability."""
    n = len(responses)

    def neg(z):
        return -combined(responses, np.maximum(z, 0) * budget)

    cons = ({"type": "eq", "fun": lambda z: np.sum(z) - 1.0},)
    best_z, best_v = None, np.inf
    for z0 in _starts(n, n_starts, seed):
        res = minimize(neg, z0, method="SLSQP", bounds=[(0, 1)] * n, constraints=cons,
                       options={"ftol": 1e-12, "maxiter": 500})
        z = _normalise(res.x)
        v = neg(z)
        if v < best_v:
            best_z, best_v = z, v
    return best_z * budget


def optimise_minimax_regret(worlds: Sequence[Sequence[Response]], budget: float,
                            n_starts: int = 12, seed: int = 0) -> np.ndarray:
    """Robust plan: the split whose worst loss across several curve choices is smallest.

    Loss in world w = best combined reach achievable in w - combined reach of this plan in w.
    """
    n = len(worlds[0])
    best = [combined(w, optimise(w, budget, n_starts, seed)) for w in worlds]

    def worst_loss(z):
        return max(b - combined(w, z * budget) for w, b in zip(worlds, best))

    cons = [{"type": "eq", "fun": lambda v: np.sum(v[:-1]) - 1.0}]
    for w, b in zip(worlds, best):
        cons.append({"type": "ineq",
                     "fun": lambda v, w=w, b=b: v[-1] - (b - combined(w, np.maximum(v[:-1], 0) * budget))})
    best_z, best_t = None, np.inf
    for z0 in _starts(n, n_starts, seed):
        res = minimize(lambda v: v[-1], np.append(z0, worst_loss(z0)), method="SLSQP",
                       bounds=[(0, 1)] * n + [(0, 1)], constraints=cons,
                       options={"ftol": 1e-12, "maxiter": 500})
        z = _normalise(res.x[:-1])
        t = worst_loss(z)
        if t < best_t:
            best_z, best_t = z, t
    return best_z * budget
