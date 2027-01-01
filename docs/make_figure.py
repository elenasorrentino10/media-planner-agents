"""Draw the README's opening figure from the saved run of the `inventory-shock` brief.

Reads docs/runs/inventory-shock.json (written by `python run.py`, data seed 42)
and writes docs/inventory-shock.png. No number is typed by hand: every label
comes from the run file.

    pip install matplotlib
    python docs/make_figure.py
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).parent
run = json.loads((HERE / "runs" / "inventory-shock.json").read_text(encoding="utf-8"))
brief = run["brief"]
budget = brief["budget"]
shocked = next(iter(brief["inventory_shock"]))  # the publisher that sells out

INK, MUTED, GRID = "#1f2328", "#6e7781", "#d0d7de"
ACCENT = "#b35900"  # one accent colour: the publisher that sold out
plt.rcParams.update({
    "font.family": ["Segoe UI", "DejaVu Sans"],
    "font.size": 10.5,
    "text.color": INK,
    "axes.edgecolor": GRID,
    "axes.labelcolor": MUTED,
    "xtick.color": MUTED,
    "ytick.color": INK,
})


def spend(plan):
    """Spend per publisher, in the order of the plan, plus the unspent share."""
    rows = [(p["publisher"], p["cost"] / budget) for p in plan["publishers"]]
    return rows, plan["leftover_share"], plan["person_reach"]


bars = [
    ("One pass, no agents", *spend(run["baseline"]["final_plan"])),
    (f"Agents, after round {run['rounds']}", *spend(run["final_plan"])),
]

fig, ax = plt.subplots(figsize=(9, 3.1), dpi=150)
greys = ["#57606a", "#8c959f", "#afb8c1", "#d0d7de"]
for y, (label, rows, unspent, reach) in zip([1, 0], bars):
    left, g = 0.0, iter(greys)
    for name, share in rows:
        colour = ACCENT if name == shocked else next(g)
        ax.barh(y, share, left=left, height=0.52, color=colour, edgecolor="white", linewidth=1)
        if share > 0.06:
            ax.text(left + share / 2, y, name.replace("Editore ", ""), ha="center", va="center",
                    color="white" if colour in (ACCENT, greys[0], greys[1]) else INK, fontsize=9.5)
        left += share
    ax.barh(y, unspent, left=left, height=0.52, color="white", edgecolor=ACCENT,
            hatch="////", linewidth=1)
    ax.text(1.012, y + 0.07, f"{unspent:.1%} unspent", va="center", fontsize=10,
            color=ACCENT, fontweight="bold")
    ax.text(1.012, y - 0.17, f"reach {reach:.1%} (target {brief['target_reach']:.0%})", va="center", fontsize=9.5, color=MUTED)

ax.set_yticks([1, 0], [b[0] for b in bars])
ax.set_xlim(0, 1)
ax.set_xticks([0, 0.25, 0.5, 0.75, 1], ["0", "25%", "50%", "75%", "100%"])
ax.set_xlabel(f"share of the {budget:,.0f} € budget booked, by publisher (A–E)")
ax.tick_params(axis="y", length=0)
for side in ("top", "right", "left"):
    ax.spines[side].set_visible(False)

target = brief["target_reach"]
fig.suptitle(
    f"{shocked} sells out at booking. One pass leaves "
    f"{bars[0][2]:.1%} of the budget unspent;\n"
    f"the analyst's feedback moves it to other publishers and the plan reaches the {target:.0%} target.",
    x=0.02, y=0.98, ha="left", fontsize=11.5, fontweight="bold",
)
fig.text(0.02, 0.02, f"Invented market (seed 42). Reach measured by the analyst's NBD model. "
         f"Source: docs/runs/{brief['id']}.json", fontsize=8.5, color=MUTED)
fig.subplots_adjust(left=0.2, right=0.80, top=0.74, bottom=0.27)
fig.savefig(HERE / "inventory-shock.png", facecolor="white")
print("wrote", HERE / "inventory-shock.png")
