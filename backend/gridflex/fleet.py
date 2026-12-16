"""A simulated fleet. Nothing here is measured: names, sizes and prices are invented.

The same seed always gives the same fleet and the same responses.
"""

import random
from dataclasses import dataclass

# kind: (label, capacity kW, price p/kWh, max half hours, reliability, share of fleet)
KINDS = {
    "battery": ("Home batteries", (80, 320), (19, 31), (3, 5), (0.95, 0.99), 0.32),
    "ev": ("EV chargers", (60, 240), (9, 17), (4, 8), (0.82, 0.94), 0.24),
    "heat_pump": ("Heat pumps", (50, 180), (13, 22), (2, 3), (0.86, 0.95), 0.18),
    "cold_store": ("Cold store", (120, 420), (12, 21), (2, 4), (0.92, 0.98), 0.16),
    "generator": ("Diesel generator", (200, 600), (15, 24), (6, 12), (0.96, 0.99), 0.10),
}

# Seconds to respond. Only emergency mode uses these.
RESPONSE_S = {
    "battery": (1, 4),
    "ev": (5, 30),
    "heat_pump": (30, 90),
    "cold_store": (15, 60),
    "generator": (10, 45),
}

PLACES = (
    "Alder Road", "Brook Lane", "Canal Street", "Dean Hill", "Elm Grove", "Ferry Road",
    "Garth Lane", "Hawthorn Way", "Ivy Bank", "Kiln Lane", "Lock Side", "Mill Road",
    "North Quay", "Orchard Close", "Park Row", "Quarry Road", "Rowan Drive", "Station Road",
    "Tannery Yard", "Weir Street",
)  # fmt: skip

BATTERY_EFFICIENCY = 0.88  # assumed round trip
DIESEL_G_PER_KWH = 700  # assumed, about 0.7 kg CO2 for each kWh generated


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    kind: str
    capacity_kw: int
    price_p: float
    max_slots: int
    reliability: float  # chance of responding in any half hour
    response_s: int

    @property
    def expected_kw(self) -> float:
        return self.capacity_kw * self.reliability


def build_fleet(seed: int, size: int = 48) -> list[Device]:
    rng = random.Random(f"fleet-{seed}")
    kinds = [kind for kind, spec in KINDS.items() for _ in range(max(1, round(spec[5] * size)))]
    kinds = (kinds + ["battery"] * size)[:size]
    places = list(PLACES)
    rng.shuffle(places)
    fleet = []
    for i, kind in enumerate(kinds):
        label, capacity, price, slots, reliability, _ = KINDS[kind]
        place = places[i % len(places)]
        id = f"{kind}-{i + 1:03d}"
        fleet.append(
            Device(
                id=id,
                name=f"{label}, {place}",
                kind=kind,
                capacity_kw=rng.randrange(capacity[0], capacity[1] + 1, 10),
                price_p=round(rng.uniform(*price), 1),
                max_slots=rng.randint(*slots),
                reliability=round(rng.uniform(*reliability), 2),
                # Drawn separately, so adding it did not change the fleets.
                response_s=random.Random(f"response-{seed}-{id}").randint(*RESPONSE_S[kind]),
            )
        )
    return fleet


def responds(seed: int, day: str, device: Device, slot: int) -> bool:
    """Whether a device does what it was asked. Fixed by the seed, so a replay is exact."""
    return random.Random(f"{seed}|{day}|{device.id}|{slot}").random() < device.reliability


def carbon_change(device: Device, now: float, overnight: float, late: float) -> float:
    """Extra gCO2 per kWh delivered. Negative means the swap saves carbon.

    Batteries were charged overnight, with losses. Chargers, heat pumps and cold stores
    use the energy later in the evening instead. Generators burn diesel.
    """
    if device.kind == "generator":
        return DIESEL_G_PER_KWH - now
    if device.kind == "battery":
        return overnight / BATTERY_EFFICIENCY - now
    return late - now
