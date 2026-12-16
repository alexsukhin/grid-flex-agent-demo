import { useEffect, useState } from 'react';
import { get } from './api.js';
import DayChart from './DayChart.jsx';
import Moment from './Moment.jsx';
import { carbon, dayName, number, pounds } from './format.js';

const PRIORITIES = [
  [0, 'lowest cost'],
  [100, 'cost, then carbon'],
  [500, 'lowest carbon'],
];
const MARGINS = [0, 1, 2, 3, 5];

/** Start on the busiest half hour, where there is something to see. */
const busiest = (slots) =>
  slots.reduce((best, slot, i) => (slot.load_kw > slots[best].load_kw ? i : best), 0);

export default function App() {
  const [source, setSource] = useState('recorded');
  const [days, setDays] = useState(null);
  const [settings, setSettings] = useState({ day: null, carbon_price: 100, margin_pct: 3, seed: 2 });
  const [run, setRun] = useState(null);
  const [test, setTest] = useState(null);
  const [canReword, setCanReword] = useState(false);
  const [at, setAt] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const control = new AbortController();
    setLoading(true);
    setError(null);
    Promise.all([
      get('days', { source }, control.signal),
      get('backtest', { source }, control.signal),
    ])
      .then(([list, result]) => {
        const dates = list.days.map((d) => d.date);
        setDays(dates);
        setTest(result);
        setCanReword(list.reword);
        // The busiest recorded day, or the latest live one.
        const first = source === 'recorded' ? '2026-12-07' : dates.at(-1);
        setSettings((s) => ({ ...s, day: dates.includes(first) ? first : dates.at(-1) }));
      })
      .catch((e) => {
        if (e.name === 'AbortError') return;
        setError(e.message);
        setLoading(false);
      });
    return () => control.abort();
  }, [source, attempt]);

  useEffect(() => {
    if (!settings.day || !days?.includes(settings.day)) return undefined;
    const control = new AbortController();
    setLoading(true);
    setError(null);
    get('run', { source, ...settings }, control.signal)
      .then((result) => {
        setRun(result);
        setAt((now) => (now === 0 || result.date !== run?.date ? busiest(result.slots) : now));
        setLoading(false);
        if (canReword) {
          get('reword', { source, ...settings }, control.signal)
            .then(({ text }) => text && setRun({ ...result, text }))
            .catch(() => {}); // the plain sentences stay
        }
      })
      .catch((e) => {
        if (e.name === 'AbortError') return;
        setError(e.message);
        setLoading(false);
      });
    return () => control.abort();
    // `source` is left out: changing it reloads the list of days, which sets a new day.
  }, [settings, days]);

  const set = (key) => (event) =>
    setSettings((s) => ({
      ...s,
      [key]: key === 'day' ? event.target.value : Number(event.target.value),
    }));

  const changeSource = (event) => {
    setDays(null);
    setSettings((s) => ({ ...s, day: null }));
    setSource(event.target.value);
  };

  return (
    <main>
      <header>
        <h1>Grid Flex</h1>
        <p>
          Every afternoon, a neighbourhood feeder decides which batteries, chargers and other
          devices to call on so the evening peak stays under its limit. The demand is real. The
          feeder and its devices are simulated.
        </p>
      </header>

      <form onSubmit={(event) => event.preventDefault()}>
        <label>
          Data
          <select value={source} onChange={changeSource}>
            <option value="recorded">Recorded days</option>
            <option value="live">Latest week</option>
          </select>
        </label>
        <label>
          Day
          <select value={settings.day ?? ''} onChange={set('day')} disabled={!days}>
            {!days && <option value="">Loading</option>}
            {days?.map((date) => (
              <option key={date} value={date}>
                {dayName(date, { weekday: 'short', day: 'numeric', month: 'short' })}
              </option>
            ))}
          </select>
        </label>
        <label>
          Choose for
          <select value={settings.carbon_price} onChange={set('carbon_price')}>
            {PRIORITIES.map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Safety margin
          <select value={settings.margin_pct} onChange={set('margin_pct')}>
            {MARGINS.map((value) => (
              <option key={value} value={value}>
                {value ? `${value}%` : 'none'}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={() => setSettings((s) => ({ ...s, seed: (s.seed % 9999) + 1 }))}
        >
          Try other devices
        </button>
      </form>

      {error && (
        <div className="problem" role="alert">
          <p>{error}</p>
          <button type="button" onClick={() => setAttempt((n) => n + 1)}>
            Try again
          </button>
          {source === 'live' && (
            <button type="button" onClick={() => changeSource({ target: { value: 'recorded' } })}>
              Use recorded days
            </button>
          )}
        </div>
      )}

      {!run && !error && <p className="waiting">Planning the day…</p>}

      {run && (
        <div className={loading || error ? 'result stale' : 'result'} aria-busy={loading}>
          <section>
            <h2>{dayName(run.date)}</h2>
            <p className="outcome" role="status">
              {run.text}
            </p>
            <DayChart run={run} at={at} onMove={setAt} />
          </section>

          <Moment run={run} slot={run.slots[at]} />

          <section>
            <h2>The whole day</h2>
            <dl>
              <div>
                <dt>Energy taken off the peak</dt>
                <dd>
                  {number(run.summary.removed_kwh)} <small>kWh</small>
                </dd>
              </div>
              <div>
                <dt>Paid to device owners</dt>
                <dd>{pounds(run.summary.cost_gbp)}</dd>
              </div>
              <div>
                <dt>Carbon, compared with doing nothing</dt>
                <dd>{carbon(run.summary.carbon_kg)}</dd>
              </div>
            </dl>
          </section>

          {test && (
            <section>
              <h2>How good is the forecast?</h2>
              <p>
                Average error over {test.days} {source === 'live' ? 'live' : 'recorded'} days, for
                the next half hour and for the whole evening seen from {test.issued}. The plan uses
                the last one.
              </p>
              <table>
                <thead>
                  <tr>
                    <th scope="col">Method</th>
                    <th scope="col">Next half hour</th>
                    <th scope="col">Evening</th>
                  </tr>
                </thead>
                <tbody>
                  {test.models.map((m) => (
                    <tr key={m.model}>
                      <th scope="row">{m.model}</th>
                      <td>{m.next_half_hour_pct.toFixed(1)}%</td>
                      <td>{m.plan_pct.toFixed(1)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}

          <section>
            <h2>What is real here</h2>
            <p>
              National demand, market price and carbon intensity are real, every half hour, in UTC.
              Demand is scaled down so that 38,500 MW nationally would fill the feeder.
            </p>
            <p>
              The feeder, the {run.summary.fleet} devices, their prices and whether each one
              responds are made up, and stay the same each time for the same choice of devices.
              Carbon savings assume batteries charged between 02:00 and 05:00, and other devices
              catch up after 22:00.
            </p>
          </section>

          <details>
            <summary>Every half hour as a table</summary>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Time</th>
                    <th scope="col">Forecast</th>
                    <th scope="col">Load</th>
                    <th scope="col">Taken off</th>
                    <th scope="col">After</th>
                    <th scope="col">Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {run.slots.map((s) => (
                    <tr key={s.time}>
                      <th scope="row">{s.time}</th>
                      <td>{s.forecast_kw === null ? '–' : number(s.forecast_kw)}</td>
                      <td>{number(s.load_kw)}</td>
                      <td>{s.removed_kw ? number(s.removed_kw) : '–'}</td>
                      <td>{number(s.after_kw)}</td>
                      <td>{s.cost_gbp ? pounds(s.cost_gbp) : '–'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </div>
      )}

      <footer>
        <p>
          Contains BMRS data © Elexon Limited copyright and database right 2026, used under the{' '}
          <a href="https://www.elexon.co.uk/data/balancing-mechanism-reporting-agent/copyright-licence-bmrs-data/">
            BMRS data licence
          </a>
          . Carbon intensity from the{' '}
          <a href="https://carbonintensity.org.uk/">Carbon Intensity API</a> by NESO, licensed under{' '}
          <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.
        </p>
        <p>
          <a href="https://github.com/alexsukhin/grid-flex-agent-demo">Source code</a>
        </p>
      </footer>
    </main>
  );
}
