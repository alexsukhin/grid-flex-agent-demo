# Grid Flex

Three software agents stop a local power line from overloading. They forecast the evening peak, pick which batteries, EV chargers and heat pumps should help, and send the orders.

**[Try it](https://grid-flex-mu.vercel.app)** · Finalist, AI Agent Hackathon x DEG · [Original demo video](https://www.youtube.com/watch?v=Fs1ccy__-T8)

![The main screen: a drawn street beside a chart of the day's load against the feeder limit](docs/screenshot.png)

- Replays 14 days of real British demand and carbon data. The power line and devices are simulated.
- Kept 7 of 11 overloaded days under the limit, using only what was known at 14:00.
- The agents are ordinary programs, not language models.

## Run it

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

Then open http://localhost:5104.

Built with Python, FastAPI, SciPy and React. [How it works, full results and limits](docs/details.md).

Made by Alexander Sukhin. Contains BMRS data © Elexon Limited copyright and database right 2026 ([licence](https://www.elexon.co.uk/data/balancing-mechanism-reporting-agent/copyright-licence-bmrs-data/)). Carbon data from [NESO](https://carbonintensity.org.uk/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
