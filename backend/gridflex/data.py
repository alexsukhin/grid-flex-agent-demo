"""Half-hourly GB demand, price and carbon intensity, live or from a recorded file.

All times are UTC. A day is a list of 48 slots, slot 0 starting at 00:00.
"""

import csv
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

SLOTS = 48
RECORDED = Path(__file__).resolve().parent.parent / "data" / "recorded.csv"
ELEXON = "https://data.elexon.co.uk/bmrs/api/v1"
CARBON = "https://api.carbonintensity.org.uk"
LIVE_DAYS = 8
CACHE_SECONDS = 30 * 60


class DataError(RuntimeError):
    """The real data could not be read or is incomplete."""


@dataclass(frozen=True)
class Day:
    date: str
    demand_mw: tuple[float, ...]
    price: tuple[float, ...]  # GBP/MWh, day-ahead and intraday market index
    carbon_actual: tuple[float, ...]  # gCO2/kWh, estimated outturn
    carbon_forecast: tuple[float, ...]  # gCO2/kWh


def slot_of(stamp: str) -> tuple[str, int]:
    """'2026-12-08T17:30:00Z' -> ('2026-12-08', 35)."""
    return stamp[:10], int(stamp[11:13]) * 2 + (1 if stamp[14:16] == "30" else 0)


def slot_time(slot: int) -> str:
    return f"{slot // 2 % 24:02d}:{'30' if slot % 2 else '00'}"


def build_days(rows: dict[tuple[str, int], dict]) -> list[Day]:
    """Turn slot rows into days, dropping any day with missing demand, price or carbon."""
    days = []
    for day in sorted({d for d, _ in rows}):
        slots = [rows.get((day, s), {}) for s in range(SLOTS)]
        if any(s.get(k) is None for s in slots for k in ("demand", "price", "forecast")):
            continue
        days.append(
            Day(
                date=day,
                demand_mw=tuple(s["demand"] for s in slots),
                price=tuple(s["price"] for s in slots),
                # The outturn estimate is sometimes missing; the forecast is the closest value.
                carbon_actual=tuple(
                    s["forecast"] if s.get("actual") is None else s["actual"] for s in slots
                ),
                carbon_forecast=tuple(s["forecast"] for s in slots),
            )
        )
    return days


def fetch_rows(start: date, end: date, client: httpx.Client) -> dict[tuple[str, int], dict]:
    """Read every slot from start to end (inclusive) from the two public APIs."""
    rows: dict[tuple[str, int], dict] = {}

    def put(stamp: str, **values) -> None:
        rows.setdefault(slot_of(stamp), {}).update(values)

    def get(url: str, **params) -> list[dict]:
        response = client.get(url, params=params)
        response.raise_for_status()
        return response.json()["data"]

    # Settlement days follow UK local time, so ask for a day either side.
    for row in get(
        f"{ELEXON}/demand/outturn",
        settlementDateFrom=str(start - timedelta(days=1)),
        settlementDateTo=str(end + timedelta(days=1)),
        format="json",
    ):
        put(row["startTime"], demand=row["initialDemandOutturn"])

    cursor = start
    while cursor <= end:  # the market index endpoint allows 7 days per request
        last = min(cursor + timedelta(days=6), end)
        for row in get(
            f"{ELEXON}/balancing/pricing/market-index",
            **{"from": f"{cursor}T00:00Z", "to": f"{last}T23:30Z"},
            dataProviders="APXMIDP",
            format="json",
        ):
            put(row["startTime"], price=row["price"])
        cursor = last + timedelta(days=1)

    for row in get(f"{CARBON}/intensity/{start}T00:00Z/{end + timedelta(days=1)}T00:00Z"):
        put(row["from"], **{k: row["intensity"][k] for k in ("forecast", "actual")})

    wanted = {str(start + timedelta(days=i)) for i in range((end - start).days + 1)}
    return {key: value for key, value in rows.items() if key[0] in wanted}


def save_rows(rows: dict[tuple[str, int], dict], path: Path = RECORDED) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(
            ["date", "time_utc", "demand_mw", "price_gbp_mwh", "carbon_forecast", "carbon_actual"]
        )
        for (day, slot), row in sorted(rows.items()):
            values = [row.get(k) for k in ("demand", "price", "forecast", "actual")]
            out.writerow([day, slot_time(slot)] + ["" if v is None else v for v in values])


def load_recorded(path: Path = RECORDED) -> list[Day]:
    number = lambda text: float(text) if text else None  # noqa: E731
    rows = {}
    with path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows[slot_of(f"{r['date']}T{r['time_utc']}")] = {
                "demand": number(r["demand_mw"]),
                "price": number(r["price_gbp_mwh"]),
                "forecast": number(r["carbon_forecast"]),
                "actual": number(r["carbon_actual"]),
            }
    return build_days(rows)


class Source:
    """Serves recorded days, or the latest complete days from the live APIs."""

    def __init__(self, client_factory=lambda: httpx.Client(timeout=15), clock=time.monotonic):
        self._client_factory = client_factory
        self._clock = clock
        self._recorded: list[Day] | None = None
        self._live: tuple[float, list[Day]] | None = None

    def days(self, source: str) -> list[Day]:
        return self._live_days() if source == "live" else self._recorded_days()

    def _recorded_days(self) -> list[Day]:
        if self._recorded is None:
            self._recorded = load_recorded()
        return self._recorded

    def _live_days(self) -> list[Day]:
        if self._live and self._clock() - self._live[0] < CACHE_SECONDS:
            return self._live[1]
        yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
        try:
            with self._client_factory() as client:
                rows = fetch_rows(yesterday - timedelta(days=LIVE_DAYS - 1), yesterday, client)
        except (httpx.HTTPError, KeyError, ValueError) as error:
            raise DataError("The live data services did not answer.") from error
        days = build_days(rows)
        if len(days) < 2:
            raise DataError("The live data services returned too few complete days.")
        self._live = (self._clock(), days)
        return days
