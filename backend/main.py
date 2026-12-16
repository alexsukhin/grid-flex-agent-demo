"""HTTP API.  Run from this folder: uvicorn main:app --port 5104"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from gridflex.data import DataError, Source
from gridflex.explain import explain, llm_ready, reword
from gridflex.forecast import backtest
from gridflex.run import DEFAULTS, ISSUED, LAST, feeder_loads, run_day

app = FastAPI(title="Grid Flex")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("ALLOWED_ORIGINS", "http://localhost:5114").split(","),
    allow_methods=["GET"],
)
source = Source()

SourceName = Literal["recorded", "live"]


def load(name: str):
    try:
        return source.days(name)
    except DataError as error:
        raise HTTPException(503, str(error)) from error


@lru_cache(maxsize=256)
def cached_run(days: tuple, index: int, seed: int, carbon_price: float, margin_pct: float) -> dict:
    run = run_day(list(days), index, seed, carbon_price, margin_pct)
    return run | {"text": explain(run)}


def find_run(name: str, day: str | None, seed: int, carbon_price: float, margin_pct: float) -> dict:
    days = load(name)
    dates = [d.date for d in days]
    if day is not None and day not in dates[1:]:
        raise HTTPException(404, "That day is not available.")
    index = dates.index(day) if day else len(days) - 1
    return cached_run(tuple(days), index, seed, carbon_price, margin_pct)


Seed = Annotated[int, Query(ge=0, le=9999)]
CarbonPrice = Annotated[float, Query(ge=0, le=2000)]
Margin = Annotated[float, Query(ge=0, le=10)]


@app.get("/api/days")
def get_days(source: SourceName = "recorded") -> dict:
    """Days that can be replayed. The first is left out because it is only history."""
    days = load(source)[1:]
    return {
        "days": [{"date": d.date} for d in days],
        "defaults": DEFAULTS,
        "reword": llm_ready(),
    }


@app.get("/api/run")
def get_run(
    source: SourceName = "recorded",
    day: str | None = None,
    seed: Seed = DEFAULTS["seed"],
    carbon_price: CarbonPrice = DEFAULTS["carbon_price"],
    margin_pct: Margin = DEFAULTS["margin_pct"],
) -> dict:
    return find_run(source, day, seed, carbon_price, margin_pct)


@app.get("/api/reword")
def get_reword(
    source: SourceName = "recorded",
    day: str | None = None,
    seed: Seed = DEFAULTS["seed"],
    carbon_price: CarbonPrice = DEFAULTS["carbon_price"],
    margin_pct: Margin = DEFAULTS["margin_pct"],
) -> dict:
    return {"text": reword(find_run(source, day, seed, carbon_price, margin_pct)["text"])}


@app.get("/api/backtest")
def get_backtest(source: SourceName = "recorded") -> dict:
    days = load(source)
    return backtest(days, feeder_loads(days), ISSUED, LAST)


# When the frontend has been built, serve it from here too.
dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True))
