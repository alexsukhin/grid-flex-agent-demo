"""One day, start to finish: forecast, plan, ask, and see what happened.

Everything is a pure function of the day's data and the settings, so a run can be repeated.
"""

from .data import SLOTS, Day, slot_time
from .dispatch import dispatch
from .fleet import build_fleet, carbon_change, responds
from .forecast import forecast_day
from .optimise import HOURS, solve

# The feeder is invented. National demand is scaled so that 38,500 MW would fill it.
LIMIT_KW = 15_000
KW_PER_MW = LIMIT_KW / 38_500
ISSUED = 28  # the plan is made at 14:00
LAST = 43  # and covers every half hour up to 22:00
OVERNIGHT = range(4, 10)  # 02:00 to 05:00, when batteries charge
LATE = range(44, 48)  # 22:00 to 24:00, when delayed use happens

DEFAULTS = {"seed": 2, "carbon_price": 100, "margin_pct": 3.0, "fleet_size": 48}


def feeder_loads(days: list[Day]) -> list[list[float]]:
    return [[mw * KW_PER_MW for mw in day.demand_mw] for day in days]


def mean(values, slots) -> float:
    return sum(values[s] for s in slots) / len(slots)


def carbon_table(fleet, values, overnight: float, slots) -> dict[int, list[float]]:
    late = mean(values, LATE)
    return {s: [carbon_change(d, values[s], overnight, late) for d in fleet] for s in slots}


def run_day(
    days: list[Day],
    index: int,
    seed: int = DEFAULTS["seed"],
    carbon_price: float = DEFAULTS["carbon_price"],
    margin_pct: float = DEFAULTS["margin_pct"],
    fleet_size: int = DEFAULTS["fleet_size"],
) -> dict:
    if not 0 < index < len(days):
        raise ValueError("The first day only provides history for the forecast.")
    day = days[index]
    loads = feeder_loads(days)
    load = loads[index]

    forecast = forecast_day(loads, index, ISSUED, LAST)
    margin = LIMIT_KW * margin_pct / 100
    need = {s: max(0.0, kw + margin - LIMIT_KW) for s, kw in forecast.items()}

    fleet = build_fleet(seed, fleet_size)
    overnight = mean(day.carbon_actual, OVERNIGHT)  # already known by 14:00
    expected_carbon = carbon_table(fleet, day.carbon_forecast, overnight, forecast)
    plan = solve(fleet, need, expected_carbon, carbon_price)
    planned = [(fleet[i], expected_carbon[s][i]) for s, used in plan.uses.items() for i in used]
    key = f"{day.date}|{seed}|{carbon_price}|{margin_pct}|{fleet_size}"
    messages = dispatch(fleet, plan.uses, day.date, key, slot_time(ISSUED))

    # What happened: real demand, and simulated devices that sometimes fail to respond.
    actual_carbon = carbon_table(fleet, day.carbon_actual, overnight, range(SLOTS))
    slots = []
    for s in range(SLOTS):
        uses = []
        for i in plan.uses.get(s, []):
            device = fleet[i]
            kwh = device.capacity_kw * HOURS if responds(seed, day.date, device, s) else 0.0
            uses.append(
                {
                    "id": device.id,
                    "name": device.name,
                    "kind": device.kind,
                    "kw": device.capacity_kw,
                    "responded": kwh > 0,
                    "price_p": device.price_p,
                    "cost_gbp": round(kwh * device.price_p / 100, 2),
                    "carbon_kg": round(kwh * actual_carbon[s][i] / 1000, 1),
                }
            )
        uses.sort(key=lambda u: (-u["kw"], u["id"]))
        removed = sum(u["kw"] for u in uses if u["responded"])
        slots.append(
            {
                "time": slot_time(s),
                "load_kw": round(load[s]),
                "forecast_kw": round(forecast[s]) if s in forecast else None,
                "need_kw": round(need.get(s, 0)),
                "short_kw": round(plan.shortfall_kw.get(s, 0)),
                "removed_kw": removed,
                "after_kw": round(load[s] - removed),
                "cost_gbp": round(sum(u["cost_gbp"] for u in uses), 2),
                "carbon_kg": round(sum(u["carbon_kg"] for u in uses), 1),
                "price_gbp_mwh": day.price[s],
                "grid_carbon": day.carbon_actual[s],
                "uses": uses,
            }
        )

    over = lambda k: [x for x in slots if x[k] > LIMIT_KW]  # noqa: E731
    return {
        "date": day.date,
        "settings": {
            "seed": seed,
            "carbon_price": carbon_price,
            "margin_pct": margin_pct,
            "fleet_size": fleet_size,
        },
        "limit_kw": LIMIT_KW,
        "issued": slot_time(ISSUED),
        "until": slot_time(LAST + 1),
        "fleet": [{"id": d.id, "name": d.name, "kind": d.kind, "kw": d.capacity_kw} for d in fleet],
        "slots": slots,
        "summary": {
            "peak_kw": max(x["load_kw"] for x in slots),
            "peak_time": max(slots, key=lambda x: x["load_kw"])["time"],
            "peak_after_kw": max(x["after_kw"] for x in slots),
            "over_before": len(over("load_kw")),
            "over_after": len(over("after_kw")),
            "worst_after_kw": max([x["after_kw"] - LIMIT_KW for x in over("after_kw")], default=0),
            "removed_kwh": sum(x["removed_kw"] for x in slots) * HOURS,
            "devices": len({i for chosen in plan.uses.values() for i in chosen}),
            "fleet": len(fleet),
            "helped": len({u["id"] for x in slots for u in x["uses"] if u["responded"]}),
            "asked": sum(len(x["uses"]) for x in slots),
            "missed": sum(not u["responded"] for x in slots for u in x["uses"]),
            "short_kw": round(max(plan.shortfall_kw.values(), default=0)),
            "cost_gbp": round(sum(x["cost_gbp"] for x in slots), 2),
            "carbon_kg": round(sum(x["carbon_kg"] for x in slots), 1),
            # If every device responded, at the forecast carbon intensity.
            "planned_cost_gbp": round(sum(d.capacity_kw * HOURS * d.price_p for d, _ in planned) / 100, 2),
            "planned_carbon_kg": round(sum(d.capacity_kw * HOURS * g for d, g in planned) / 1000, 1),
        },
        "solver": {"timed_out": plan.timed_out, "gap_pct": round(plan.gap * 100, 2)},
        "dispatch": messages,
    }
