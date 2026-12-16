"""One day, start to finish: the agents plan at 14:00, then the real evening is replayed.

Everything is a pure function of the day's data and the settings, so a run can be repeated.
"""

from .agents import DispatchAgent, OptimisationAgent, PredictionAgent
from .agents.optimisation import EMERGENCY_KW
from .data import SLOTS, Day, slot_time
from .explain import steps
from .feeder import ISSUED, KW_PER_MW, LATE, LIMIT_KW, OVERNIGHT, SETTLED
from .fleet import build_fleet, carbon_change, responds
from .log import Log
from .optimise import HOURS

DEFAULTS = {"seed": 2, "carbon_price": 100, "margin_pct": 3.0, "mode": "auto", "fleet_size": 48}


def feeder_loads(days: list[Day]) -> list[list[float]]:
    return [[mw * KW_PER_MW for mw in day.demand_mw] for day in days]


def mean(values, slots) -> float:
    return sum(values[s] for s in slots) / len(slots)


def carbon_table(fleet, values, overnight: float, slots) -> dict[int, list[float]]:
    late = mean(values, LATE)
    return {s: [carbon_change(d, values[s], overnight, late) for d in fleet] for s in slots}


def severity(over_kw: float) -> str | None:
    """The first version used 5,000 and 10,000 kW, for random loads ten times further over."""
    if over_kw <= 0:
        return None
    return "severe" if over_kw >= 1000 else "moderate" if over_kw >= 500 else "minor"


def run_day(
    days: list[Day],
    index: int,
    seed: int = DEFAULTS["seed"],
    carbon_price: float = DEFAULTS["carbon_price"],
    margin_pct: float = DEFAULTS["margin_pct"],
    mode: str = DEFAULTS["mode"],
    fleet_size: int = DEFAULTS["fleet_size"],
    network=None,
) -> dict:
    if not 0 < index < len(days):
        raise ValueError("The first day only provides history for the forecast.")
    day = days[index]
    loads = feeder_loads(days)
    load = loads[index]
    fleet = build_fleet(seed, fleet_size)
    overnight = mean(day.carbon_actual, OVERNIGHT)  # already known by 14:00

    log = Log()
    key = f"{day.date}|{seed}|{carbon_price}|{margin_pct}|{mode}|{fleet_size}"
    predictor, optimiser = PredictionAgent(log), OptimisationAgent(log)
    dispatcher = DispatchAgent(log, fleet, day.date, key, network)

    for s in range(ISSUED):
        predictor.watch(s, load[s])
    prediction = predictor.predict(loads, index, margin_pct)
    choice, planned_g = None, 0.0
    if any(prediction.need_kw.values()):
        devices = dispatcher.discover()
        carbon = carbon_table(devices, day.carbon_forecast, overnight, prediction.kw)
        choice = optimiser.choose(devices, prediction, carbon, carbon_price, mode)
        planned_g = sum(
            devices[i].capacity_kw * HOURS * carbon[s][i]
            for s, used in choice.plan.uses.items()
            for i in used
        )
        if choice.orders:
            dispatcher.confirm(choice, prediction)

    # What happened: real demand, and simulated devices that sometimes fail to respond.
    called = {}
    if choice:
        called = {s: [choice.devices[i] for i in used] for s, used in choice.plan.uses.items()}
    slots, unpaid = [], 0.0
    for s in range(SLOTS):
        chosen = called.get(s, [])
        carbon = carbon_table(chosen, day.carbon_actual, overnight, [s])[s]
        uses = []
        for device, grams in zip(chosen, carbon):
            kwh = device.capacity_kw * HOURS if responds(seed, day.date, device, s) else 0.0
            worth = round(kwh * device.price_p / 100, 2)
            unpaid += 0 if choice.paid else worth
            uses.append(
                {
                    "id": device.id,
                    "name": device.name,
                    "kind": device.kind,
                    "kw": device.capacity_kw,
                    "responded": kwh > 0,
                    "cost_gbp": worth if choice.paid else 0.0,
                    "carbon_kg": round(kwh * grams / 1000, 1),
                }
            )
        uses.sort(key=lambda u: (-u["kw"], u["id"]))
        removed = sum(u["kw"] for u in uses if u["responded"])
        after = round(load[s]) - removed
        if uses:
            dispatcher.report(s, uses, after)
        if s == SETTLED:
            predictor.review(prediction, load)
        if s >= ISSUED:
            predictor.watch(s, after)
        slots.append(
            {
                "time": slot_time(s),
                "load_kw": round(load[s]),
                "forecast_kw": round(prediction.kw[s]) if s in prediction.kw else None,
                "removed_kw": removed,
                "after_kw": after,
                "uses": uses,
            }
        )

    before = [x["load_kw"] - LIMIT_KW for x in slots if x["load_kw"] > LIMIT_KW]
    still = [x["after_kw"] - LIMIT_KW for x in slots if x["after_kw"] > LIMIT_KW]
    uses = [u for x in slots for u in x["uses"]]
    peak = max(slots, key=lambda x: x["load_kw"])
    summary = {
        "peak_kw": peak["load_kw"],
        "peak_time": peak["time"],
        "severity": severity(peak["load_kw"] - LIMIT_KW),
        "mode": choice.mode if choice else None,
        "over_before": len(before),
        "over_after": len(still),
        "worst_after_kw": max(still, default=0),
        "removed_kwh": sum(x["removed_kw"] for x in slots) * HOURS,
        "fleet": len(fleet),
        "devices": len({u["id"] for u in uses}),
        "helped": len({u["id"] for u in uses if u["responded"]}),
        "asked": len(uses),
        "missed": sum(not u["responded"] for u in uses),
        "cost_gbp": round(sum(u["cost_gbp"] for u in uses), 2),
        "unpaid_gbp": round(unpaid, 2),  # what an emergency would have cost at incentive prices
        "carbon_kg": round(sum(u["carbon_kg"] for u in uses), 1),
        # The plan itself: every device answering, at the forecast carbon intensity.
        "offered_gbp": round(choice.offered_gbp, 2) if choice else 0.0,
        "planned_carbon_kg": round(planned_g / 1000, 1),
        "forecast_over_kw": round(max(0, prediction.over_kw)),
    }
    if choice and choice.orders:
        dispatcher.settle(summary, choice.paid)

    return {
        "date": day.date,
        "settings": {
            "seed": seed,
            "carbon_price": carbon_price,
            "margin_pct": margin_pct,
            "mode": mode,
            "fleet_size": fleet_size,
        },
        "limit_kw": LIMIT_KW,
        "emergency_kw": EMERGENCY_KW,
        "network": dispatcher.network.name,
        "fleet": [{"id": d.id, "name": d.name, "kind": d.kind, "kw": d.capacity_kw} for d in fleet],
        "slots": slots,
        "summary": summary,
        "solver": {
            "timed_out": bool(choice and choice.plan.timed_out),
            "gap_pct": round(choice.plan.gap * 100, 2) if choice else 0.0,
        },
        # The sort is stable, so entries from the same half hour keep their order.
        "log": sorted(log.entries, key=lambda e: e["slot"]),
        "steps": steps(prediction, choice, summary, margin_pct, carbon_price),
    }
