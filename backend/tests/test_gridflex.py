import random
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

import main
from gridflex.data import SLOTS, DataError, Source, build_days, load_recorded, slot_of, slot_time
from gridflex.agents import OptimisationAgent
from gridflex.agents.network import SandboxNetwork
from gridflex.agents.optimisation import EMERGENCY_KW, TOO_SLOW_S
from gridflex.explain import reword
from gridflex.feeder import ISSUED, LAST, LIMIT_KW
from gridflex.fleet import build_fleet, carbon_change
from gridflex.forecast import SameTimeYesterday, Smoothing, backtest, forecast_day
from gridflex.optimise import GAP, brute_force, fill, objective, solve
from gridflex.log import Log
from gridflex.run import feeder_loads, run_day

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
    plan = solve(fleet, need, carbon, 100, time_limit=0.01)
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


def entries(run, *actions):
    return [e for e in run["log"] if e["action"] in actions]


def messages(run):
    return [e["action"] for e in run["log"] if e["action"].endswith(("_sent", "_received"))]


ROUND = [f"{step}_{way}" for step in ("discover", "confirm", "status") for way in ("sent", "received")]


def test_sandbox_failure_falls_back_and_says_so():
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500)))
    run = run_day(DAYS, index_of("2026-12-09"), network=SandboxNetwork("http://x", client))
    assert run["network"] == "local stand-in"
    assert "did not answer" in entries(run, "stand_in_used")[0]["text"]
    assert messages(run) == ROUND


def test_sandbox_with_unknown_devices_falls_back():
    reply = {"message": {"catalogs": [{"beckn:items": [{"beckn:id": "someone-else"}]}]}}
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=reply)))
    run = run_day(DAYS, index_of("2026-12-09"), network=SandboxNetwork("http://x", client))
    assert "listed none of these devices" in entries(run, "stand_in_used")[0]["text"]
    assert run["summary"]["asked"] > 0


# Agents, log and modes


def test_log_follows_the_agents_in_order():
    run = run_day(DAYS, index_of("2026-12-07"))
    planning = [(e["agent"], e["action"]) for e in run["log"] if e["slot"] == ISSUED][:8]
    assert planning == [
        ("prediction", "telemetry_read"),
        ("prediction", "overload_detected"),
        ("dispatch", "discover_sent"),
        ("dispatch", "discover_received"),
        ("optimisation", "mode_selected"),
        ("optimisation", "devices_selected"),
        ("dispatch", "confirm_sent"),
        ("dispatch", "confirm_received"),
    ]
    slots = [e["slot"] for e in run["log"]]
    assert slots == sorted(slots)
    assert messages(run) == ROUND


def test_log_matches_what_happened():
    run = run_day(DAYS, index_of("2026-12-07"))
    used = [s for s in run["slots"] if s["uses"]]
    called = entries(run, "devices_called")
    assert [e["time"] for e in called] == [s["time"] for s in used]
    for entry, slot in zip(called, used):
        assert {c["id"]: c["answered"] for c in entry["details"]["called"]} == {
            u["id"]: u["responded"] for u in slot["uses"]
        }
        assert entry["warning"] == any(not u["responded"] for u in slot["uses"])
    order = entries(run, "confirm_sent")[0]["details"]["message"]["order"]
    assert {i["beckn:orderedItem"] for i in order["beckn:orderItems"]} == {
        u["id"] for s in used for u in s["uses"]
    }
    settled = entries(run, "status_received")[0]["details"]["message"]["order"]
    assert settled["beckn:payment"]["amount"] == run["summary"]["cost_gbp"]


def test_a_missed_overload_is_logged_and_sends_no_messages():
    run = run_day(DAYS, index_of("2026-12-13"))
    assert messages(run) == []
    assert run["summary"]["mode"] is None
    crossed = entries(run, "limit_crossed")
    assert crossed and all(e["warning"] for e in crossed)
    assert entries(run, "forecast_checked")


def test_emergency_rule():
    agent = OptimisationAgent(Log())
    assert agent.pick_mode(EMERGENCY_KW - 1, "auto") == "incentive"
    assert agent.pick_mode(EMERGENCY_KW, "auto") == "emergency"
    assert agent.pick_mode(0, "emergency") == "emergency"
    assert agent.pick_mode(9_999, "incentive") == "incentive"


def test_a_very_large_overload_becomes_an_emergency():
    busy = DAYS[:6] + [replace(DAYS[6], demand_mw=[mw * 1.2 for mw in DAYS[6].demand_mw])]
    run = run_day(busy, 6)
    assert run["summary"]["mode"] == "emergency"
    assert entries(run, "insufficient_total_capacity")


def test_emergency_plan_is_close_to_the_fastest():
    run = run_day(DAYS, index_of("2026-12-07"), mode="emergency")
    assert not run["solver"]["timed_out"]
    assert run["solver"]["gap_pct"] <= 10


def test_emergency_is_unpaid_and_faster():
    index = index_of("2026-12-09")
    paid, urgent = (run_day(DAYS, index, mode=mode) for mode in ("incentive", "emergency"))
    assert paid["summary"]["cost_gbp"] > 0 and paid["summary"]["unpaid_gbp"] == 0
    assert urgent["summary"]["cost_gbp"] == 0 and urgent["summary"]["unpaid_gbp"] > 0
    order = entries(urgent, "confirm_sent")[0]["details"]["message"]["order"]
    assert "beckn:payment" not in order
    assert order["beckn:orderAttributes"]["beckn:priority"] == "highest"
    assert "£" not in " ".join(s["text"] for s in urgent["steps"])

    def seconds(run):
        chosen = entries(run, "devices_selected")[0]["details"]["selected"]
        assert chosen
        return [d["responds_in_s"] for d in chosen]

    assert max(seconds(urgent)) <= TOO_SLOW_S
    assert sum(seconds(urgent)) / len(seconds(urgent)) < sum(seconds(paid)) / len(seconds(paid))


def test_every_day_is_explained_without_a_key(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    for date in ("2026-12-05", "2026-12-09", "2026-12-13"):
        steps = run_day(DAYS, index_of(date))["steps"]
        assert {s["agent"] for s in steps} == {"prediction", "optimisation", "dispatch"}
        assert all(s["text"] and s["waiting"] for s in steps)


def test_rewording_is_optional(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert reword("text") is None
    monkeypatch.setenv("LLM_API_KEY", "test")
    monkeypatch.setenv("LLM_BASE_URL", "http://x")
    reply = {"choices": [{"message": {"content": " Shorter. "}}]}
    good = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=reply)))
    bad = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    assert reword("text", client=good) == "Shorter."
    assert reword("text", client=bad) is None


# API


def test_api():
    client = TestClient(main.app)
    days = client.get("/api/days").json()["days"]
    assert len(days) == 13
    run = client.get("/api/run", params={"day": "2026-12-07"}).json()
    assert run["date"] == "2026-12-07" and len(run["steps"]) == 4
    line = client.get("/api/summary", params={"day": "2026-12-07"}).json()
    assert line["severity"] == "severe" and line["over_after"] == 0
    assert client.get("/api/reword").json()["texts"][0] is None
    assert client.get("/api/run", params={"mode": "panic"}).status_code == 422
    assert client.get("/api/run", params={"day": "2026-12-01"}).status_code == 404
    assert client.get("/api/run", params={"seed": -1}).status_code == 422


def test_api_reports_live_failure(monkeypatch):
    def fail(name):
        raise DataError("The live data services did not answer.")

    monkeypatch.setattr(main.source, "days", fail)
    response = TestClient(main.app).get("/api/run", params={"source": "live"})
    assert response.status_code == 503
    assert response.json()["detail"] == "The live data services did not answer."


def test_only_recorded_answers_are_reused(monkeypatch):
    client = TestClient(main.app)
    assert client.get("/api/days").headers["cdn-cache-control"] == "max-age=86400"
    assert "cdn-cache-control" not in client.get("/api/run?day=1999-01-01").headers
    monkeypatch.setattr(main.source, "days", lambda name: DAYS)
    assert "cdn-cache-control" not in client.get("/api/days?source=live").headers
