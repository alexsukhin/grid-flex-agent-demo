import random

import httpx
import pytest
from fastapi.testclient import TestClient

import main
from gridflex.data import SLOTS, DataError, Source, build_days, load_recorded, slot_of, slot_time
from gridflex.dispatch import SandboxNetwork, dispatch
from gridflex.explain import reword
from gridflex.fleet import build_fleet, carbon_change
from gridflex.forecast import SameTimeYesterday, Smoothing, backtest, forecast_day
from gridflex.optimise import GAP, brute_force, fill, objective, solve
from gridflex.run import ISSUED, LAST, LIMIT_KW, feeder_loads, run_day

DAYS = load_recorded()


def index_of(date):
    return [d.date for d in DAYS].index(date)


# Data


def test_recorded_days_are_complete():
    assert len(DAYS) == 14
    for day in DAYS:
        assert len(day.demand_mw) == len(day.price) == len(day.carbon_actual) == SLOTS
        assert min(day.demand_mw) > 10_000


def test_times_round_trip():
    assert slot_of("2026-12-08T17:30:00Z") == ("2026-12-08", 35)
    assert slot_time(35) == "17:30"


def test_days_with_missing_slots_are_dropped():
    full = {("a", s): {"demand": 1, "price": 1, "forecast": 5, "actual": None} for s in range(SLOTS)}
    assert build_days(full)[0].carbon_actual[0] == 5  # falls back to the forecast
    del full["a", 3]
    assert build_days(full) == []


def test_live_failure_is_reported():
    def refuse(request):
        raise httpx.ConnectError("down")

    source = Source(lambda: httpx.Client(transport=httpx.MockTransport(refuse)))
    with pytest.raises(DataError):
        source.days("live")


# Forecast


def test_smoothing_keeps_its_state():
    model = Smoothing(alpha=0.5)
    for load in (100, 200, 200):
        model.observe(0, 0, load)
    assert model.predict(0, 1) == 175


def test_yesterday_baseline():
    model = SameTimeYesterday()
    model.observe(0, 10, 42)
    assert model.predict(1, 10) == 42


def test_forecast_never_looks_ahead():
    loads = feeder_loads(DAYS)
    before = forecast_day(loads, 5, ISSUED, LAST)
    changed = [list(day) for day in loads]
    changed[5][ISSUED:] = [0] * (SLOTS - ISSUED)
    changed[6:] = [[0] * SLOTS for _ in changed[6:]]
    assert forecast_day(changed, 5, ISSUED, LAST) == before


def test_planner_is_the_best_of_the_three_on_recorded_days():
    models = backtest(DAYS, feeder_loads(DAYS), ISSUED, LAST)["models"]
    assert min(models, key=lambda m: m["plan_pct"])["used"]


# Optimiser


def small_case(seed):
    rng = random.Random(seed)
    fleet = build_fleet(seed, 5)
    need = {s: rng.uniform(0, 900) for s in (34, 35, 36)}
    carbon = {s: [rng.uniform(-200, 400) for _ in fleet] for s in need}
    return fleet, need, carbon


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.parametrize("carbon_price", [0, 500])
def test_matches_brute_force(seed, carbon_price):
    fleet, need, carbon = small_case(seed)
    best = brute_force(fleet, need, carbon, carbon_price)
    found = solve(fleet, need, carbon, carbon_price).objective_p
    assert best - 1e-6 <= found <= best + abs(best) * GAP + 1e-6


@pytest.mark.parametrize("seed", range(12))
def test_fallback_is_safe_on_small_cases(seed):
    fleet, need, carbon = small_case(seed)
    best = brute_force(fleet, need, carbon, 100)
    uses = fill(fleet, need, carbon, 100, {s: [] for s in need})
    assert objective(fleet, need, carbon, 100, uses) >= best - 1e-6
    for i, device in enumerate(fleet):
        assert sum(i in used for used in uses.values()) <= device.max_slots
    for used in uses.values():
        assert len(set(used)) == len(used)


@pytest.mark.parametrize("size, need_kw, timed_out", [(48, 900.0, True), (1000, 12_000.0, False)])
def test_no_time_to_search_still_gives_a_good_plan(size, need_kw, timed_out):
    fleet = build_fleet(2, size)
    rng = random.Random(1)
    need = {s: need_kw for s in range(30, 40)}
    carbon = {s: [rng.uniform(-100, 300) for _ in fleet] for s in need}
    plan = solve(fleet, need, carbon, 100, time_limit=0)
    assert plan.timed_out == timed_out
    assert plan.gap < (0.1 if timed_out else GAP)
    assert max(plan.shortfall_kw.values()) < 1e-6
    for i, device in enumerate(fleet):
        assert sum(i in used for used in plan.uses.values()) <= device.max_slots


def test_respects_device_limits_and_reports_shortfall():
    fleet = build_fleet(1, 4)
    need = {s: 50_000.0 for s in range(30, 40)}
    plan = solve(fleet, need, {s: [0.0] * 4 for s in need})
    for i, device in enumerate(fleet):
        assert sum(i in used for used in plan.uses.values()) <= device.max_slots
    for s in need:
        expected = sum(fleet[i].expected_kw for i in plan.uses[s])
        assert plan.shortfall_kw[s] == pytest.approx(need[s] - expected)


def test_nothing_needed_and_nothing_available():
    assert solve(build_fleet(1), {30: 0.0}, {30: [0.0] * 48}).uses == {}
    assert solve([], {30: 100.0}, {30: []}).shortfall_kw == {30: 100.0}


def test_carbon_price_steers_away_from_diesel():
    fleet = [d for d in build_fleet(3, 60) if d.kind in ("generator", "battery")]
    need = {34: 900.0}
    carbon = {34: [carbon_change(d, 250, 100, 200) for d in fleet]}

    def diesel(price):
        return sum(fleet[i].kind == "generator" for i in solve(fleet, need, carbon, price).uses[34])

    assert diesel(0) > 0
    assert diesel(500) == 0


# A whole day


def test_runs_repeat_exactly():
    assert run_day(DAYS, 6, seed=3) == run_day(DAYS, 6, seed=3)
    assert run_day(DAYS, 6, seed=3) != run_day(DAYS, 6, seed=4)


def test_totals_add_up():
    run = run_day(DAYS, index_of("2026-12-07"))
    for slot in run["slots"]:
        assert slot["after_kw"] == slot["load_kw"] - slot["removed_kw"]
        assert slot["removed_kw"] == sum(u["kw"] for u in slot["uses"] if u["responded"])
        assert all(u["cost_gbp"] == 0 for u in slot["uses"] if not u["responded"])
    summary = run["summary"]
    assert summary["over_before"] == sum(s["load_kw"] > LIMIT_KW for s in run["slots"])
    assert summary["over_after"] < summary["over_before"]


def test_a_quiet_day_finishes_without_an_overload():
    run = run_day(DAYS, index_of("2026-12-05"))
    assert run["summary"]["over_before"] == 0
    assert run["summary"]["asked"] == 0


# Messages and wording


def test_sandbox_failure_falls_back_and_says_so():
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500)))
    result = dispatch(
        build_fleet(1), {34: [0]}, "2026-12-07", "key", "14:00", SandboxNetwork("http://x", client)
    )
    assert "did not answer" in result["via"]
    assert [m["action"] for m in result["messages"]] == ["discover", "confirm", "status"]


def test_rewording_is_optional(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert reword("text") is None
    monkeypatch.setenv("LLM_API_KEY", "test")
    monkeypatch.setenv("LLM_BASE_URL", "http://x")
    reply = {"choices": [{"message": {"content": " Shorter. "}}]}
    good = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=reply)))
    bad = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    assert reword("text", good) == "Shorter."
    assert reword("text", bad) is None


# API


def test_api():
    client = TestClient(main.app)
    days = client.get("/api/days").json()["days"]
    assert len(days) == 13
    run = client.get("/api/run", params={"day": "2026-12-07"}).json()
    assert run["date"] == "2026-12-07" and "1,332 kW" in run["text"]
    assert client.get("/api/run", params={"day": "2026-12-01"}).status_code == 404
    assert client.get("/api/run", params={"seed": -1}).status_code == 422


def test_api_reports_live_failure(monkeypatch):
    def fail(name):
        raise DataError("The live data services did not answer.")

    monkeypatch.setattr(main.source, "days", fail)
    response = TestClient(main.app).get("/api/run", params={"source": "live"})
    assert response.status_code == 503
    assert response.json()["detail"] == "The live data services did not answer."
