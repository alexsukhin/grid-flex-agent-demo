"""HTTP API.  Run from this folder: uvicorn main:app --port 5104"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from gridflex.data import DataError, Source
from gridflex.explain import llm_ready, reword
from gridflex.feeder import ISSUED, LAST
from gridflex.forecast import backtest
from gridflex.run import DEFAULTS, feeder_loads, run_day

app = FastAPI(title="Grid Flex")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("ALLOWED_ORIGINS", "http://localhost:5114").split(","),
    allow_methods=["GET"],
)
source = Source()

REPEATABLE = {"/api/days", "/api/run", "/api/summary", "/api/backtest"}


@app.middleware("http")
async def let_host_reuse_answers(request: Request, call_next):
    """The recorded days never change, so a host such as Vercel can work each answer out once."""
    response = await call_next(request)
    recorded = request.query_params.get("source", "recorded") == "recorded"
    if request.url.path in REPEATABLE and recorded and response.status_code == 200:
        response.headers["CDN-Cache-Control"] = "max-age=86400"
    return response


SourceName = Literal["recorded", "live"]


def load(name: str):
    try:
        return source.days(name)
    except DataError as error:
        raise HTTPException(503, str(error)) from error


@lru_cache(maxsize=256)
def cached_run(days: tuple, index: int, *settings) -> dict:
    return run_day(list(days), index, *settings)


Seed = Annotated[int, Query(ge=0, le=9999)]
CarbonPrice = Annotated[float, Query(ge=0, le=2000)]
Margin = Annotated[float, Query(ge=0, le=10)]
Mode = Literal["auto", "incentive", "emergency"]


@app.get("/api/days")
def get_days(source: SourceName = "recorded") -> dict:
    """Days that can be replayed. The first is left out because it is only history."""
    days = load(source)[1:]
    return {
        "days": [{"date": d.date} for d in days],
        "defaults": DEFAULTS,
        "reword": llm_ready(),
    }


def find_run(
    source: SourceName = "recorded",
    day: str | None = None,
    seed: Seed = DEFAULTS["seed"],
    carbon_price: CarbonPrice = DEFAULTS["carbon_price"],
    margin_pct: Margin = DEFAULTS["margin_pct"],
    mode: Mode = DEFAULTS["mode"],
) -> dict:
    days = load(source)
    dates = [d.date for d in days]
    if day is not None and day not in dates[1:]:
        raise HTTPException(404, "That day is not available.")
    index = dates.index(day) if day else len(days) - 1
    return cached_run(tuple(days), index, seed, carbon_price, margin_pct, mode)


Run = Annotated[dict, Depends(find_run)]


@app.get("/api/run")
def get_run(run: Run) -> dict:
    return run


@app.get("/api/summary")
def get_summary(run: Run) -> dict:
    """One line of the history. The page asks for one day at a time."""
    return {"date": run["date"], "limit_kw": run["limit_kw"]} | run["summary"]


@app.get("/api/reword")
def get_reword(run: Run) -> dict:
    """Each step in a language model's words, or null where it is off or failed."""
    emergency = run["summary"]["mode"] == "emergency"
    return {"texts": [reword(step["text"], emergency) for step in run["steps"]]}


@app.get("/api/backtest")
def get_backtest(source: SourceName = "recorded") -> dict:
    days = load(source)
    return backtest(days, feeder_loads(days), ISSUED, LAST)


# When the frontend has been built, serve it from here too.
dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True))
