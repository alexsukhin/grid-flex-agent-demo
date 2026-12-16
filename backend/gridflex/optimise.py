"""Choose which devices to use in which half hours.

A mixed-integer programme, solved by HiGHS through SciPy:

    minimise    cost of every use + SHORTFALL_P for every kWh still missing
    subject to  in each half hour, expected reduction + shortfall >= what is needed
                each device is used for at most max_slots half hours

A use costs its price plus its carbon change multiplied by the carbon price.

A quick plan comes first: solve the same problem with fractions allowed, keep the whole uses,
and fill what is left greedily. The fractional answer is a floor on the cost of any plan, so it
shows how good the quick plan is. Large fleets usually stop there. Otherwise HiGHS searches for
a better plan until its time limit, and the cheaper of the two is used.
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
TIME_LIMIT = 10  # seconds
GAP = 0.015  # stop within 1.5% of the best possible cost; going closer takes far longer


@dataclass(frozen=True)
class Plan:
    uses: dict[int, list[int]]  # slot -> indexes into the fleet
    shortfall_kw: dict[int, float]
    objective_p: float
    gap: float  # how far the answer may be from the best possible one
    seconds: float
    timed_out: bool = False


def use_cost(device: Device, carbon_g: float, carbon_price: float) -> float:
    """Pence for one half hour of one device. carbon_price is GBP per tonne."""
    carbon_p = carbon_g * carbon_price / 10_000  # g/kWh * GBP/t -> p/kWh
    return device.capacity_kw * HOURS * (device.price_p + carbon_p)


def solve(
    fleet: list[Device],
    need_kw: dict[int, float],
    carbon: dict[int, list[float]],
    carbon_price: float = 0,
    time_limit: float = TIME_LIMIT,
    max_gap: float = GAP,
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
    problem = {
        "c": cost,
        "constraints": LinearConstraint(
            csr_array((values, (rows, cols)), shape=(m + n, n * m + m)),
            [need_kw[s] for s in slots] + [0] * n,
            [np.inf] * m + [d.max_slots for d in fleet],
        ),
        "bounds": Bounds(0, [1] * (n * m) + [np.inf] * m),
    }
    def whole(x) -> dict[int, list[int]]:
        table = np.asarray(x[: n * m]).reshape(m, n) > 1 - 1e-6
        return {s: np.flatnonzero(row).tolist() for s, row in zip(slots, table)}

    def total(uses) -> float:
        return objective(fleet, need_kw, carbon, carbon_price, uses)

    relaxed = milp(**problem)
    if relaxed.x is None:
        raise RuntimeError(f"No plan found: {relaxed.message}")
    uses = fill(fleet, need_kw, carbon, carbon_price, whole(relaxed.x))
    found, floor, timed_out = total(uses), relaxed.fun, False
    if found - floor > max_gap * abs(found):
        result = milp(
            **problem,
            integrality=[1] * (n * m) + [0] * m,
            options={"mip_rel_gap": max_gap, "time_limit": time_limit},
        )
        timed_out = result.status == 1
        floor = max(floor, result.mip_dual_bound or -np.inf)
        if result.x is not None and total(whole(result.x)) < found:
            uses = whole(result.x)
            found = total(uses)
    shortfall = {
        s: max(0.0, round(need_kw[s] - sum(expected[i] for i in uses[s]), 6)) for s in slots
    }
    return Plan(
        uses,
        shortfall,
        found,
        max(0.0, (found - floor) / abs(found)) if found else 0.0,
        time.perf_counter() - started,
        timed_out,
    )


def fill(fleet, need_kw, carbon, carbon_price, uses) -> dict[int, list[int]]:
    """Cover what is still missing, hardest half hour first, then drop uses that add nothing."""
    uses = {s: list(chosen) for s, chosen in uses.items()}
    left = [d.max_slots for d in fleet]
    for chosen in uses.values():
        for i in chosen:
            left[i] -= 1

    def missing(s) -> float:
        return need_kw[s] - sum(fleet[i].expected_kw for i in uses[s])

    for s in sorted(uses, key=missing, reverse=True):
        cost = [use_cost(d, carbon[s][i], carbon_price) for i, d in enumerate(fleet)]
        while (gap := missing(s)) > 1e-9:
            free = [i for i in range(len(fleet)) if left[i] > 0 and i not in uses[s]]
            if not free:
                break
            enough = [i for i in free if fleet[i].expected_kw >= gap]
            if enough:
                pick = min(enough, key=lambda i: cost[i])
            else:
                pick = min(free, key=lambda i: cost[i] / fleet[i].expected_kw)
            uses[s].append(pick)
            left[pick] -= 1
        for i in sorted(uses[s], key=lambda i: -cost[i]):
            if cost[i] > 0 and missing(s) + fleet[i].expected_kw <= 1e-9:
                uses[s].remove(i)
                left[i] += 1
        uses[s].sort()
    return uses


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
