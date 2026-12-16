# Grid Flex

Grid Flex plans an evening on one electricity feeder. At 14:00 it forecasts the load up to 22:00,
picks which batteries, EV chargers, heat pumps, cold stores and generators to call on so the feeder
stays under its limit, then shows what happened, what it cost and what it did to carbon.

Built for the AI Agent Hackathon x DEG finalist round.
[Watch the original demo on YouTube](https://www.youtube.com/watch?v=Fs1ccy__-T8). The video shows
the hackathon version, before this rebuild.

![The main screen: a drawn street beside a chart of the day's load against the feeder limit](docs/screenshot.png)

## What is real and what is simulated

| Real | Simulated |
| --- | --- |
| National demand for Great Britain, every half hour | The feeder and its 15,000 kW limit |
| Carbon intensity of the national grid, forecast and actual | The devices, their names, sizes and prices |
| Market price (recorded and returned by the API, but not used to choose devices) | Whether each device responds |

National demand is scaled down so that 38,500 MW would exactly fill the feeder. A real
neighbourhood would have a different shape of day.

The repository includes 14 recorded days, 1 to 14 December 2026, so it works offline. The page can
also load the latest week from the live services, which need no key.

## Start it

You need Python 3.12 and [Bun](https://bun.sh).

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements-dev.txt   # .venv/bin/python on Mac and Linux

cd frontend
bun install
bun run build

cd ../backend
../.venv/Scripts/python -m uvicorn main:app --port 5104
```

Open http://localhost:5104. To work on the page, also run `bun run dev` in `frontend` and open
http://localhost:5114.

Run the tests from `backend` with `../.venv/Scripts/python -m pytest`.

## How it works

1. **Forecast** (`gridflex/forecast.py`). Takes yesterday's load at the same time and shifts it by how
   far today has been running above or below yesterday. The shift is smoothed, and kept up to date with
   every half hour seen before 14:00. Nothing after 14:00 is used.
2. **Choose** (`gridflex/optimise.py`). Every half hour from 14:00 to 22:00 is planned together as a
   mixed-integer programme. It finds the cheapest set of devices that covers the expected overload
   plus a safety margin. Cost is the device's price plus its carbon at a chosen price per tonne. Each
   device has a limit on how long it can help, and counts for its size times its reliability. If the
   fleet is too small, the plan says how much is missing.
3. **Ask** (`gridflex/dispatch.py`). Writes Beckn-style discover, confirm and status messages. They go
   to a stand-in inside the program, not to a real network.
4. **See what happened** (`gridflex/run.py`). The real demand for that evening is replayed, and some
   simulated devices fail to respond. The same settings give the same devices and responses every time.

The solver makes a quick plan first: it solves the problem allowing fractions of a device, keeps the
whole ones and fills the rest greedily. The fractional answer also gives a floor that no plan can beat.
If the quick plan is within 1.5% of that floor, it is used. If not, the HiGHS solver searches for a
better one for up to 10 seconds, and the cheaper plan wins. If time runs out, the page says so.

`backend/main.py` serves the API with FastAPI. The page is React with hand-written SVG and CSS.

## Results

Measured with `backend/scripts/measure.py` on the 13 recorded days that have a day before them. The PC
was also running other work, so the times are rough.

**Forecast.** Average error, as a share of the actual load:

| Method | Next half hour | Evening, from 14:00 |
| --- | --- | --- |
| Exponential smoothing | 5.2% | 6.2% |
| Same time yesterday | 6.6% | 5.1% |
| Yesterday, adjusted for today (used) | 1.8% | 3.4% |

**Staying under the limit.** Without help, the feeder is over its limit for 31 hours in total. A larger
safety margin costs more and prevents more:

| Safety margin | Hours over the limit | Paid to device owners |
| --- | --- | --- |
| 0% | 20 | £2,228 |
| 1% | 13.5 | £2,878 |
| 2% | 11.5 | £3,619 |
| 3% (default) | 6 | £4,677 |
| 5% | 3 | £6,811 |

At the default margin, 7 of the 11 days that would have gone over stayed under. The other four were:

- 13 December: the forecast missed the overload, so nobody was called.
- 2, 3 and 9 December: devices helped, but the load still went over, by 303 kW at worst.

**Carbon.** What the plans would cost if every device responded, averaged over five simulated fleets:

| Carbon price | Cost | Carbon compared with doing nothing |
| --- | --- | --- |
| £0 per tonne | £4,842 | 75 kg more |
| £100 per tonne (default) | £4,861 | 996 kg less |
| £500 per tonne | £4,914 | 1,122 kg less |

**Solver.** Ten half hours planned together, median of three runs:

| Devices | Time | Furthest from the best possible cost |
| --- | --- | --- |
| 48 | 0.35 s | 1.11% |
| 200 | 0.01 s | 0.81% |
| 1,000 | 0.09 s | 0.13% |
| 10,000 | 3.35 s | under 0.01% |

Large fleets are quicker because the quick plan is already close enough. Across 260 planned days with
48 devices, none reached the 10-second limit. On small cases the tests compare the solver with trying
every combination.

## Limits

- Demand that is put off comes back later. The carbon figures allow for this, but the load chart does not.
- Device prices, sizes and reliability are invented, so the costs show how the method behaves, not what
  a real network would pay.
- Two weeks in one winter month is a small test. The safety margin was not tuned on separate data.
- Carbon savings assume that batteries charge from 02:00 to 05:00 and lose 12%, that other devices catch
  up after 22:00, and that diesel emits 700 g per kWh.
- When the solver does reach its time limit, the plan can differ between computers.
- Times are in UTC.

Two extras are off by default and **have not been tested against a real service**:

- `BECKN_URL` sends the messages to a Beckn sandbox instead of the stand-in.
- `LLM_API_KEY` and `LLM_BASE_URL` let `/api/reword` reword the summary with a language model. The page
  does not use it.

## Data credits

Contains BMRS data © Elexon Limited copyright and database right 2026, used under the
[BMRS data licence](https://www.elexon.co.uk/data/balancing-mechanism-reporting-agent/copyright-licence-bmrs-data/).
Carbon intensity comes from the [Carbon Intensity API](https://carbonintensity.org.uk/) by NESO, under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
