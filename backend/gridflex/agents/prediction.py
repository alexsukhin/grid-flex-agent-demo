"""Forecasts the evening, says how much help is needed, then watches what happens."""

from dataclasses import dataclass

from ..data import SLOTS, slot_time
from ..feeder import ISSUED, LAST, LIMIT_KW, SETTLED
from ..forecast import forecast_day
from ..log import Log
from ..words import count, number


@dataclass(frozen=True)
class Prediction:
    kw: dict[int, float]  # slot -> forecast load
    need_kw: dict[int, float]  # slot -> reduction to ask for, including the margin
    peak_slot: int

    @property
    def over_kw(self) -> float:
        """Forecast peak above the limit, without the margin. Negative when it is below."""
        return self.kw[self.peak_slot] - LIMIT_KW


class PredictionAgent:
    name = "prediction"

    def __init__(self, log: Log):
        self.log = log
        self.is_over = False

    def predict(self, loads: list[list[float]], index: int, margin_pct: float) -> Prediction:
        seen = index * SLOTS + ISSUED
        latest = loads[index][ISSUED - 1]
        self.log.add(
            ISSUED,
            self.name,
            "telemetry_read",
            f"Read {number(seen)} half hours of load. The latest is {number(latest)} kW.",
            {"half_hours": seen, "latest_kw": round(latest)},
        )
        forecast = forecast_day(loads, index, ISSUED, LAST)
        margin = LIMIT_KW * margin_pct / 100
        need = {s: max(0.0, kw + margin - LIMIT_KW) for s, kw in forecast.items()}
        result = Prediction(forecast, need, max(forecast, key=forecast.get))
        peak = f"{number(forecast[result.peak_slot])} kW at {slot_time(result.peak_slot)}"
        details = {
            "forecast_kw": {slot_time(s): round(kw) for s, kw in forecast.items()},
            "needed_kw": {slot_time(s): round(kw) for s, kw in need.items() if kw > 0},
        }
        ask = f"Asked for up to {number(max(need.values()))} kW off."
        if result.over_kw > 0:
            over = number(result.over_kw)
            text = f"Overload forecast: {peak}, {over} kW over the limit. {ask}"
            self.log.add(ISSUED, self.name, "overload_detected", text, details)
        elif any(need.values()):
            text = f"Forecast a peak of {peak}, inside the {margin_pct:g}% safety margin. {ask}"
            self.log.add(ISSUED, self.name, "margin_at_risk", text, details)
        else:
            text = f"Forecast a peak of {peak}, far enough under the limit. No help needed."
            self.log.add(ISSUED, self.name, "no_overload", text, details)
        return result

    def watch(self, slot: int, after_kw: float) -> None:
        """Note when the load crosses the limit, in either direction."""
        over = after_kw > LIMIT_KW
        details = {"load_kw": round(after_kw)}
        if over and not self.is_over:
            text = f"Load is over the limit, by {number(after_kw - LIMIT_KW)} kW."
            self.log.add(slot, self.name, "limit_crossed", text, details, warning=True)
        elif self.is_over and not over:
            text = f"Load is back under the limit, at {number(after_kw)} kW."
            self.log.add(slot, self.name, "back_under", text, details)
        self.is_over = over

    def review(self, prediction: Prediction, load: list[float]) -> None:
        """Compare the forecast with the real load, before any help."""
        gaps = {s: load[s] - kw for s, kw in prediction.kw.items()}
        error = 100 * sum(abs(gap) / load[s] for s, gap in gaps.items()) / len(gaps)
        worst = max(gaps, key=lambda s: abs(gaps[s]))
        side = "too low" if gaps[worst] > 0 else "too high"
        self.log.add(
            SETTLED,
            self.name,
            "forecast_checked",
            f"Checked {count(len(gaps), 'half hour')}. The forecast was {error:.1f}% out on average, "
            f"and at worst {number(abs(gaps[worst]))} kW {side}, at {slot_time(worst)}.",
            {
                "average_error_pct": round(error, 2),
                "actual_minus_forecast_kw": {slot_time(s): round(gap) for s, gap in gaps.items()},
            },
        )
