"""Three saturation curves used in media planning, and how to fit them to data.

Each curve maps weekly spend x (in euros) to a response y (here: reach share, 0..1).

    hill:  y = a * x^s / (x^s + h^s)    a = ceiling, h = half-saturation spend, s = shape
                                         (s > 1 gives an S-shaped curve)
    log:   y = a * ln(1 + x / b)         no ceiling: it keeps growing slowly
    exp:   y = a * (1 - exp(-x / b))     ceiling a, always concave

All three are zero at zero spend and increasing. They are the usual "plausible"
choices; none of them is the true reach model used to generate the data (see synth.py).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import curve_fit

CURVES = ("hill", "log", "exp")


def hill(x, a, h, s):
    x = np.maximum(np.asarray(x, dtype=float), 0.0)
    return a * x**s / (x**s + h**s)


def log_curve(x, a, b):
    x = np.maximum(np.asarray(x, dtype=float), 0.0)
    return a * np.log1p(x / b)


def exp_curve(x, a, b):
    x = np.maximum(np.asarray(x, dtype=float), 0.0)
    return a * (1.0 - np.exp(-x / b))


FUNCS = {"hill": hill, "log": log_curve, "exp": exp_curve}


@dataclass
class Fit:
    curve: str
    params: tuple
    r2: float
    rmse: float
    aic: float

    def __call__(self, x):
        return FUNCS[self.curve](x, *self.params)


def _starts(curve: str, x: np.ndarray, y: np.ndarray) -> list[tuple]:
    xm, ym = float(np.median(x)), float(np.max(y))
    if curve == "hill":
        return [(min(ym * c, 0.99), xm * m, s)
                for c in (1.2, 2.0, 4.0) for m in (0.5, 1.0, 3.0) for s in (0.8, 1.0, 1.5, 2.5)]
    return [(ym * c, xm * m) for c in (0.5, 1.0, 2.0, 5.0) for m in (0.3, 1.0, 3.0, 10.0)]


def _bounds(curve: str, x: np.ndarray):
    big = float(np.max(x)) * 1e3
    if curve == "hill":
        return [1e-6, 1e-6, 0.3], [1.0, big, 6.0]  # ceiling cannot exceed the whole universe
    if curve == "exp":
        return [1e-6, 1e-6], [1.0, big]
    return [1e-6, 1e-6], [10.0, big]


def fit_curve(curve: str, x, y) -> Fit:
    """Least-squares fit from several starting points; keeps the best one."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    f = FUNCS[curve]
    lo, hi = _bounds(curve, x)
    best = None
    for p0 in _starts(curve, x, y):
        p0 = np.clip(p0, np.array(lo) * 1.0001, np.array(hi) * 0.9999)
        try:
            p, _ = curve_fit(f, x, y, p0=p0, bounds=(lo, hi), maxfev=20000)
        except (RuntimeError, ValueError):
            continue
        rss = float(np.sum((y - f(x, *p)) ** 2))
        if best is None or rss < best[1]:
            best = (tuple(float(v) for v in p), rss)
    if best is None:
        raise RuntimeError(f"could not fit {curve}")
    params, rss = best
    n, k = len(x), len(params)
    tss = float(np.sum((y - y.mean()) ** 2))
    aic = float(n * np.log(max(rss, 1e-300) / n) + 2 * k)  # guard: a perfect fit has rss = 0
    return Fit(curve, params, 1 - rss / tss, (rss / n) ** 0.5, aic)


def fit_all(x, y) -> dict[str, Fit]:
    return {c: fit_curve(c, x, y) for c in CURVES}
