"""Choose which devices to use in which half hours.

A mixed-integer programme, solved by HiGHS through SciPy:

    minimise    cost of every use + SHORTFALL_P for every kWh still missing
    subject to  in each half hour, expected reduction + shortfall >= what is needed
                each device is used for at most max_slots half hours

A use costs its price plus its carbon change multiplied by the carbon price.
"""

import itertools
import time
from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_array

from .fleet import Device

HOURS = 0.5
SHORTFALL_P = 10_000  # pence per kWh: only fall short when there is no other way
GAP = 0.01  # stop within 1% of the best possible answer; going closer takes far longer


@dataclass(frozen=True)
class Plan:
    uses: dict[int, list[int]]  # slot -> indexes into the fleet
    shortfall_kw: dict[int, float]
    objective_p: float
    gap: float  # how far the answer may be from the best possible one
    seconds: float


def use_cost(device: Device, carbon_g: float, carbon_price: float) -> float:
    """Pence for one half hour of one device. carbon_price is GBP per tonne."""
    carbon_p = carbon_g * carbon_price / 10_000  # g/kWh * GBP/t -> p/kWh
    return device.capacity_kw * HOURS * (device.price_p + carbon_p)


def solve(
    fleet: list[Device],
    need_kw: dict[int, float],
    carbon: dict[int, list[float]],
    carbon_price: float = 0,
    time_limit: float = 10,
) -> Plan:
    started = time.perf_counter()
    slots = [s for s, kw in need_kw.items() if kw > 0]
    n, m = len(fleet), len(slots)
    if not slots:
        return Plan({}, {}, 0.0, 0.0, 0.0)
    if not fleet:
        missing = {s: float(need_kw[s]) for s in slots}
        return Plan({s: [] for s in slots}, missing, sum(missing.values()) * HOURS * SHORTFALL_P, 0, 0)

    # Variables: x[slot, device] for every pair, then one shortfall per slot.
    cost = [use_cost(d, carbon[s][i], carbon_price) for s in slots for i, d in enumerate(fleet)]
    cost += [SHORTFALL_P * HOURS] * m
    expected = [d.expected_kw for d in fleet]
    rows, cols, values = [], [], []
    for j in range(m):
        rows += [j] * (n + 1)
        cols += [j * n + i for i in range(n)] + [m * n + j]
        values += expected + [1.0]
    for i in range(n):
        rows += [m + i] * m
        cols += [j * n + i for j in range(m)]
        values += [1.0] * m
    result = milp(
        cost,
        constraints=LinearConstraint(
            csr_array((values, (rows, cols)), shape=(m + n, n * m + m)),
            [need_kw[s] for s in slots] + [0] * n,
            [np.inf] * m + [d.max_slots for d in fleet],
        ),
        bounds=Bounds(0, [1] * (n * m) + [np.inf] * m),
        integrality=[1] * (n * m) + [0] * m,
        options={"mip_rel_gap": GAP, "time_limit": time_limit},
    )
    if result.x is None:
        raise RuntimeError(f"No plan found: {result.message}")
    uses = {s: [i for i in range(n) if result.x[j * n + i] > 0.5] for j, s in enumerate(slots)}
    shortfall = {
        s: max(0.0, round(need_kw[s] - sum(expected[i] for i in uses[s]), 6)) for s in slots
    }
    return Plan(
        uses,
        shortfall,
        objective(fleet, need_kw, carbon, carbon_price, uses),
        float(result.mip_gap or 0),
        time.perf_counter() - started,
    )


def objective(fleet, need_kw, carbon, carbon_price, uses) -> float:
    total = 0.0
    for s, chosen in uses.items():
        missing = max(0.0, need_kw[s] - sum(fleet[i].expected_kw for i in chosen))
        total += missing * HOURS * SHORTFALL_P
        total += sum(use_cost(fleet[i], carbon[s][i], carbon_price) for i in chosen)
    return total


def brute_force(fleet, need_kw, carbon, carbon_price=0) -> float:
    """Best objective by trying everything. Only for checking solve() on tiny cases."""
    slots = [s for s, kw in need_kw.items() if kw > 0]
    subsets = [c for r in range(len(fleet) + 1) for c in itertools.combinations(range(len(fleet)), r)]
    best = float("inf")
    for choice in itertools.product(subsets, repeat=len(slots)):
        if all(sum(i in c for c in choice) <= d.max_slots for i, d in enumerate(fleet)):
            uses = {s: list(c) for s, c in zip(slots, choice)}
            best = min(best, objective(fleet, need_kw, carbon, carbon_price, uses))
    return best
