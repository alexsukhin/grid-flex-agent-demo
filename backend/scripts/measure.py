"""Print every number quoted in docs/details.md.  Usage: python scripts/measure.py"""

import itertools
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gridflex.data import load_recorded  # noqa: E402
from gridflex.feeder import ISSUED, LAST  # noqa: E402
from gridflex.fleet import build_fleet  # noqa: E402
from gridflex.forecast import backtest  # noqa: E402
from gridflex.optimise import solve  # noqa: E402
from gridflex.run import feeder_loads, run_day  # noqa: E402

days = load_recorded()
result = backtest(days, feeder_loads(days), ISSUED, LAST)
print(f"Forecast error, {result['from']} to {result['to']} ({result['days']} days)")
for m in result["models"]:
    print(f"  {m['model']:32} next half hour {m['next_half_hour_pct']:5.2f}%   plan {m['plan_pct']:5.2f}%")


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
for n in (48, 200, 1000, 10_000):
    fleet = build_fleet(2, n)
    total = sum(d.expected_kw for d in fleet)
    shape = [0.02, 0.05, 0.1, 0.14, 0.15, 0.13, 0.09, 0.05, 0.03, 0.01]
    need = {32 + i: total * f for i, f in enumerate(shape)}
    carbon = {s: [random.Random(f"{s}{i}").uniform(-100, 300) for i in range(n)] for s in need}
    times, gaps = [], []
    for _ in range(3):
        plan = solve(fleet, need, carbon, 100)
        times.append(plan.seconds)
        gaps.append(plan.gap)
    print(f"  new, 10 half hours together, {n:,} devices: median {sorted(times)[1]:.2f} s, within {max(gaps):.2%} of the best possible")


KEYS = ("over_before", "over_after", "cost_gbp", "unpaid_gbp", "carbon_kg", "offered_gbp", "planned_carbon_kg")
FLEETS = range(1, 6)
solved = []


def totals(**settings):
    results = [run_day(days, i, **settings) for i in range(1, len(days))]
    solved.extend(r["solver"] for r in results)
    runs = [r["summary"] for r in results]
    return {k: sum(r[k] for r in runs) for k in KEYS}


print("\nSafety margin, default fleet")
for margin in (0, 1, 2, 3, 5):
    t = totals(margin_pct=margin)
    print(f"  {margin}%  half hours over: {t['over_before']} -> {t['over_after']}   paid GBP {t['cost_gbp']:,.0f}")

print(f"\nCarbon price, margin 3%, mean of {len(FLEETS)} fleets (default fleet in brackets)")
for price in (0, 100, 500):
    every = {s: totals(carbon_price=price, seed=s) for s in FLEETS}
    for key, unit in (("offered_gbp", "GBP"), ("planned_carbon_kg", "kg CO2"), ("over_after", "half hours over")):
        values = [t[key] for t in every.values()]
        print(f"  GBP {price}/t  {unit:16} {sum(values) / len(values):8,.0f}  ({every[2][key]:,.0f})")

print("\nModes, default fleet, margin 3%")
for mode in ("incentive", "emergency"):
    t = totals(mode=mode)
    print(
        f"  {mode:9}  half hours over: {t['over_before']} -> {t['over_after']}   paid GBP {t['cost_gbp']:,.0f}"
        f"   not paid GBP {t['unpaid_gbp']:,.0f}   carbon {t['carbon_kg']:+,.0f} kg"
    )

worst = max(r["gap_pct"] for r in solved)
print(f"\n{len(solved)} days planned, {sum(r['timed_out'] for r in solved)} hit the time limit, worst gap {worst}%")
largest = 0
print("\nDefault settings, day by day")
for i in range(1, len(days)):
    s = run_day(days, i)["summary"]
    largest = max(largest, s["forecast_over_kw"])
    print(
        f"  {days[i].date}  over {s['over_before'] / 2} h -> {s['over_after'] / 2} h, worst {s['worst_after_kw']} kW,"
        f" {s['helped']} of {s['devices']} helped, {s['missed']} of {s['asked']} missed, GBP {s['cost_gbp']:,.0f}"
    )
print(f"Largest forecast overload: {largest:,} kW")
