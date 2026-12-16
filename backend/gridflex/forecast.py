"""Three simple load forecasters, and a backtest that compares them.

Each forecaster is fed observations in order and keeps its state between them.
predict(day, slot) may only be asked about a slot later than the last one observed.
"""

from .data import SLOTS, Day, slot_time

ALPHA = 0.4  # kept from the original demo, not tuned on the recorded days


class Smoothing:
    """Exponential smoothing of the load itself: one level, carried forward flat."""

    name = "Exponential smoothing"

    def __init__(self, alpha: float = ALPHA):
        self.alpha = alpha
        self.level: float | None = None

    def observe(self, day: int, slot: int, load: float) -> None:
        self.level = load if self.level is None else self.level + self.alpha * (load - self.level)

    def predict(self, day: int, slot: int) -> float:
        return self.level


class SameTimeYesterday:
    name = "Same time yesterday"

    def __init__(self):
        self.history: dict[tuple[int, int], float] = {}

    def observe(self, day: int, slot: int, load: float) -> None:
        self.history[day, slot] = load

    def predict(self, day: int, slot: int) -> float:
        return self.history[day - 1, slot]


class YesterdayAdjusted(SameTimeYesterday):
    """Yesterday's shape, moved by how far today has been running above or below it."""

    name = "Yesterday, adjusted for today"

    def __init__(self, alpha: float = ALPHA):
        super().__init__()
        self.alpha = alpha
        self.offset = 0.0

    def observe(self, day: int, slot: int, load: float) -> None:
        if (day - 1, slot) in self.history:
            gap = load - self.history[day - 1, slot]
            self.offset += self.alpha * (gap - self.offset)
        super().observe(day, slot, load)

    def predict(self, day: int, slot: int) -> float:
        return super().predict(day, slot) + self.offset


MODELS = (Smoothing, SameTimeYesterday, YesterdayAdjusted)
PLANNER = YesterdayAdjusted


def observed_until(model, loads: list[list[float]], day: int, slot: int):
    """Feed a fresh model everything up to, but not including, the given slot."""
    for d in range(day + 1):
        for s in range(SLOTS if d < day else slot):
            model.observe(d, s, loads[d][s])
    return model


def forecast_day(loads: list[list[float]], day: int, issued: int, last: int) -> dict[int, float]:
    """The plan's forecast: issued at one slot, covering every slot up to `last`."""
    model = observed_until(PLANNER(), loads, day, issued)
    return {slot: model.predict(day, slot) for slot in range(issued, last + 1)}


def backtest(days: list[Day], loads: list[list[float]], issued: int, last: int) -> dict:
    """Mean absolute error of each model, as a percentage of the actual load.

    `next`: the next half hour, all day. `plan`: the afternoon plan's whole window.
    The first day is only used as history.
    """
    rows = []
    for cls in MODELS:
        model = cls()
        next_errors, plan_errors = [], []
        for d in range(len(days)):
            for s in range(SLOTS):
                if d > 0:
                    next_errors.append(abs(model.predict(d, s) / loads[d][s] - 1))
                    if s == issued:
                        plan_errors += [
                            abs(model.predict(d, t) / loads[d][t] - 1)
                            for t in range(issued, last + 1)
                        ]
                model.observe(d, s, loads[d][s])
        rows.append(
            {
                "model": cls.name,
                "used": cls is PLANNER,
                "next_half_hour_pct": round(100 * sum(next_errors) / len(next_errors), 2),
                "plan_pct": round(100 * sum(plan_errors) / len(plan_errors), 2),
            }
        )
    return {
        "days": len(days) - 1,
        "from": days[1].date,
        "to": days[-1].date,
        "issued": slot_time(issued),
        "until": slot_time(last + 1),
        "models": rows,
    }
