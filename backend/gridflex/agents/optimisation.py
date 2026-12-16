"""Decides the mode, raises warnings and chooses the devices.

Incentive mode pays devices and picks the cheapest set, counting carbon. Emergency mode is for
a very large overload: it picks the fastest set, ignores price and carbon, and pays nothing.
"""

from collections import Counter
from dataclasses import dataclass, replace

from ..data import slot_time
from ..feeder import ISSUED
from ..fleet import Device
from ..log import Log
from ..optimise import GAP, HOURS, Plan, solve
from ..words import count, listing, number, pounds
from .prediction import Prediction

EMERGENCY_KW = 4_000  # forecast overload that switches to emergency mode, as in the first version
EMERGENCY_GAP = 0.1  # settle for a plan within 10% of the fastest, to have it sooner
SLOW_S = 20
TOO_SLOW_S = 60  # too slow to use in an emergency

KIND_WORDS = {
    "battery": ("group of home batteries", "groups of home batteries"),
    "ev": ("EV charging site",),
    "heat_pump": ("group of heat pumps", "groups of heat pumps"),
    "cold_store": ("cold store",),
    "generator": ("diesel generator",),
}


@dataclass(frozen=True)
class Choice:
    plan: Plan
    mode: str  # "incentive" or "emergency"
    devices: list[Device]  # the plan's indexes point into this list
    offered_gbp: float  # payment if every device answers

    @property
    def paid(self) -> bool:
        return self.mode == "incentive"

    @property
    def orders(self) -> list[tuple[Device, list[int]]]:
        """Each chosen device with the half hours it is asked for."""
        slots: dict[int, list[int]] = {}
        for s, used in sorted(self.plan.uses.items()):
            for i in used:
                slots.setdefault(i, []).append(s)
        return [(self.devices[i], slots[i]) for i in sorted(slots)]

    def kinds(self) -> str:
        counts = Counter(device.kind for device, _ in self.orders)
        return listing([count(n, *KIND_WORDS[kind]) for kind, n in counts.most_common()])


class OptimisationAgent:
    name = "optimisation"

    def __init__(self, log: Log):
        self.log = log

    def choose(
        self,
        devices: list[Device],
        prediction: Prediction,
        carbon: dict[int, list[float]],
        carbon_price: float,
        mode: str = "auto",
    ) -> Choice:
        mode = self.pick_mode(prediction.over_kw, mode)
        if not devices:
            self.warn("no_devices_found", "No devices were found, so nobody can be asked to help.")
        usable = devices
        if mode == "emergency":
            self.check_speed(devices)
            # The same solver, with seconds in place of pence, so the fastest set wins.
            usable = [
                replace(
                    d,
                    price_p=d.response_s,
                    max_slots=0 if d.response_s > TOO_SLOW_S else d.max_slots,
                )
                for d in devices
            ]
            carbon_price = 0
        max_gap = EMERGENCY_GAP if mode == "emergency" else GAP
        plan = solve(usable, prediction.need_kw, carbon, carbon_price, max_gap=max_gap)
        pence = sum(
            devices[i].capacity_kw * HOURS * devices[i].price_p
            for used in plan.uses.values()
            for i in used
        )
        choice = Choice(plan, mode, devices, pence / 100 if mode == "incentive" else 0.0)
        self.report(choice)
        return choice

    def pick_mode(self, over_kw: float, wanted: str) -> str:
        over_kw = max(0, over_kw)
        rule = "emergency" if over_kw >= EMERGENCY_KW else "incentive"
        mode = rule if wanted == "auto" else wanted
        if wanted == "auto":
            side = "at or above" if rule == "emergency" else "below"
            why = (
                f"the forecast overload of {number(over_kw)} kW is {side} "
                f"the {number(EMERGENCY_KW)} kW emergency line"
            )
        else:
            why = "it was set by hand"
        paid = "Devices are paid." if mode == "incentive" else "Fastest first, and nobody is paid."
        self.log.add(
            ISSUED,
            self.name,
            "mode_selected",
            f"{mode.capitalize()} mode, because {why}. {paid}",
            {
                "mode": mode,
                "set_by_hand": wanted != "auto",
                "forecast_over_kw": round(over_kw),
                "emergency_from_kw": EMERGENCY_KW,
            },
        )
        return mode

    def check_speed(self, devices: list[Device]) -> None:
        """Speed only matters in an emergency. A normal plan is agreed hours ahead."""
        slow = sum(d.response_s > SLOW_S for d in devices)
        too_slow = sum(d.response_s > TOO_SLOW_S for d in devices)
        if slow >= max(2, len(devices) * 0.5):
            text = f"{slow} of {len(devices)} devices need more than {SLOW_S} seconds to respond."
            self.warn("slow_devices", text)
        if too_slow:
            text = f"Left out {count(too_slow, 'device')} slower than {TOO_SLOW_S} seconds."
            self.warn("unusable_devices", text)

    def report(self, choice: Choice) -> None:
        plan = choice.plan
        short = max(plan.shortfall_kw.values(), default=0)
        if short >= 1:
            text = f"The devices fall up to {number(short)} kW short of what is needed."
            self.warn("insufficient_total_capacity", text)
        best = "cheapest" if choice.paid else "fastest"
        close = f"within {max(plan.gap, 0.001):.1%} of the {best} possible"
        if plan.timed_out:
            self.warn("out_of_time", f"The search was cut short. The plan is {close}.")
        requests = sum(len(used) for used in plan.uses.values())
        money = f"at {pounds(choice.offered_gbp)} if every one answers" if choice.paid else "unpaid"
        self.log.add(
            ISSUED,
            self.name,
            "devices_selected",
            f"Chose {len(choice.orders)} of {count(len(choice.devices), 'device')}, "
            f"for {count(requests, 'half-hour request')}, {money}."
            + ("" if plan.timed_out else f" The plan is {close}."),
            {
                "mode": choice.mode,
                "selected": [
                    {
                        "id": d.id,
                        "name": d.name,
                        "kw": d.capacity_kw,
                        "responds_in_s": d.response_s,
                        "price_p_per_kwh": d.price_p if choice.paid else None,
                        "half_hours": [slot_time(s) for s in slots],
                    }
                    for d, slots in choice.orders
                ],
            },
        )

    def warn(self, action: str, text: str) -> None:
        self.log.add(ISSUED, self.name, action, text, warning=True)
