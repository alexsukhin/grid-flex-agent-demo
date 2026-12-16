"""Print every number quoted in the README.  Usage: python scripts/measure.py"""

import itertools
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gridflex.data import load_recorded  # noqa: E402
from gridflex.fleet import build_fleet  # noqa: E402
from gridflex.forecast import backtest  # noqa: E402
from gridflex.optimise import solve  # noqa: E402
from gridflex.run import ISSUED, LAST, feeder_loads, run_day  # noqa: E402

days = load_recorded()
result = backtest(days, feeder_loads(days), ISSUED, LAST)
print(f"Forecast error, {result['from']} to {result['to']} ({result['days']} days)")
for m in result["models"]:
    print(f"  {m['model']:32} next half hour {m['next_half_hour_pct']:5.2f}%   plan {m['plan_pct']:5.2f}%")


KEYS = ("over_before", "over_after", "cost_gbp", "planned_cost_gbp", "planned_carbon_kg")
FLEETS = range(1, 6)


def totals(**settings):
    runs = [run_day(days, i, **settings)["summary"] for i in range(1, len(days))]
    return {k: sum(r[k] for r in runs) for k in KEYS}


print("\nSafety margin, default fleet")
for margin in (0, 1, 2, 3, 5):
    t = totals(margin_pct=margin)
    print(f"  {margin}%  half hours over: {t['over_before']} -> {t['over_after']}   paid GBP {t['cost_gbp']:,.0f}")

print(f"\nCarbon price, margin 3%, mean of {len(FLEETS)} fleets (default fleet in brackets)")
for price in (0, 100, 500):
    every = {s: totals(carbon_price=price, seed=s) for s in FLEETS}
    for key, unit in (("planned_cost_gbp", "GBP"), ("planned_carbon_kg", "kg CO2"), ("over_after", "half hours over")):
        values = [t[key] for t in every.values()]
        print(f"  GBP {price}/t  {unit:16} {sum(values) / len(values):8,.0f}  ({every[2][key]:,.0f})")


def old_solver(capacity, need):
    best = float("inf")
    for r in range(1, len(capacity) + 1):
        for subset in itertools.combinations(capacity, r):
            if need <= sum(subset) < best:
                best = sum(subset)


print("\nSolver time")
for n in (12, 16, 20):
    capacity = [random.Random(n).randint(80, 600) for _ in range(n)]
    start = time.perf_counter()
    old_solver(capacity, sum(capacity) / 2)
    print(f"  old, every combination, 1 half hour, {n} devices: {time.perf_counter() - start:.3f} s")
for n in (48, 200, 1000):
    fleet = build_fleet(7, n)
    total = sum(d.expected_kw for d in fleet)
    shape = [0.02, 0.05, 0.1, 0.14, 0.15, 0.13, 0.09, 0.05, 0.03, 0.01]
    need = {32 + i: total * f for i, f in enumerate(shape)}
    carbon = {s: [random.Random(f"{s}{i}").uniform(-100, 300) for i in range(n)] for s in need}
    times, gaps = [], []
    for _ in range(3):
        plan = solve(fleet, need, carbon, 100, time_limit=60)
        times.append(plan.seconds)
        gaps.append(plan.gap)
    print(f"  new, 10 half hours together, {n} devices: median {sorted(times)[1]:.3f} s, gap {max(gaps):.4%}")
