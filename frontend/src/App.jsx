import { useEffect, useRef, useState } from 'react';
import { get } from './api.js';
import ActivityLog from './ActivityLog.jsx';
import Agents from './Agents.jsx';
import DayChart from './DayChart.jsx';
import History from './History.jsx';
import Moment from './Moment.jsx';
import Story from './Story.jsx';
import Town from './Town.jsx';
import { strip } from './sky.js';
import { carbon, dayName, number, pounds } from './format.js';

const PRIORITIES = [
  [0, 'lowest cost'],
  [100, 'cost, then carbon'],
  [500, 'lowest carbon'],
];
const MARGINS = [0, 1, 2, 3, 5];
const FIRST = 20; // the story starts at 10:00
const LAST = 47;
const STEP_MS = 420;

/** Start on the busiest half hour, where there is something to see. */
const busiest = (slots) =>
  slots.reduce((best, s, i) => (i > FIRST && s.load_kw > slots[best].load_kw ? i : best), FIRST);

function timeOver({ over_before: before, over_after: after }) {
  if (!before) return 'None';
  return after === before ? `${before / 2} h, unchanged` : `${before / 2} h, cut to ${after / 2} h`;
}

export default function App() {
  const [source, setSource] = useState('recorded');
  const [days, setDays] = useState(null);
  const [settings, setSettings] = useState({ day: null, carbon_price: 100, margin_pct: 3, mode: 'auto', seed: 2 });
  const [run, setRun] = useState(null);
  const [test, setTest] = useState(null);
  const [canReword, setCanReword] = useState(false);
  const [reworded, setReworded] = useState(null);
  const headline = useRef(null);
  const [at, setAt] = useState(FIRST);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    if (!playing) return undefined;
    if (at >= LAST) {
      setPlaying(false);
      return undefined;
    }
    const timer = setTimeout(() => setAt((now) => now + 1), STEP_MS);
    return () => clearTimeout(timer);
  }, [playing, at]);

  const play = () => {
    if (!playing && at >= LAST) setAt(FIRST);
    else if (!playing && run && at === busiest(run.slots)) setAt(FIRST);
    setPlaying(!playing);
  };

  const move = (slot) => {
    setPlaying(false);
    setAt(slot);
  };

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
        setReworded(null);
        setAt((now) => (result.date !== run?.date ? busiest(result.slots) : now));
        setLoading(false);
        if (!canReword) return;
        get('reword', { source, ...settings }, control.signal)
          .then(({ texts }) => setReworded(texts))
          .catch(() => {}); // the agents' own words stay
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
      [key]: ['day', 'mode'].includes(key) ? event.target.value : Number(event.target.value),
    }));

  const changeSource = (event) => {
    setDays(null);
    setSettings((s) => ({ ...s, day: null }));
    setSource(event.target.value);
  };

  const openDay = (day) => {
    setPlaying(false);
    setSettings((s) => ({ ...s, day }));
    window.scrollTo(0, 0);
    headline.current.focus();
  };

  const slot = run?.slots[at];
  const emergency = run?.summary.mode === 'emergency';

  return (
    <div className={loading && run ? 'page stale' : 'page'} aria-busy={loading}>
      <header>
        <div className="bar">
          <p className="name">Grid Flex</p>
          <p className="status" role="status">
            {loading && run && 'Planning…'}
          </p>
          <label>
            <span className="hidden">Day</span>
            <select value={settings.day ?? ''} onChange={set('day')} disabled={!days}>
              {!days && <option value="">{error ? 'No days' : 'Loading'}</option>}
              {days?.map((date) => (
                <option key={date} value={date}>
                  {dayName(date, { weekday: 'long', day: 'numeric', month: 'short' })}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div ref={headline} tabIndex={-1} className="headline">
          {run ? (
            <Story run={run} />
          ) : (
            <h1>{error ? 'The plan could not load.' : 'Planning the day…'}</h1>
          )}
        </div>
        {error && (
          <div role="alert">
            <p>
              {error}
              {run && ` This is still the plan for ${dayName(run.date)}.`}
            </p>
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
      </header>

      {!run && !error && <div className="stage waiting" />}

      {run && (
        <>
          <div className="day">
            <div className="stage">
              <Town run={run} at={at} />
              <DayChart run={run} at={at} first={FIRST} onMove={move} playing={playing} />
            </div>

            <div className="player">
              <button type="button" onClick={play} aria-label={playing ? 'Pause' : 'Play the day'}>
                <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
                  <path d={playing ? 'M3 1h4v16H3zM11 1h4v16h-4z' : 'M3 1l14 8-14 8z'} />
                </svg>
                <span>{playing ? 'Pause' : 'Play the day'}</span>
              </button>
              <input
                type="range"
                min={FIRST}
                max={LAST}
                value={at}
                onChange={(event) => move(Number(event.target.value))}
                style={{ '--strip': strip(FIRST, LAST) }}
                aria-label="Time of day"
                aria-valuetext={`${slot.time}, ${number(slot.after_kw)} kW`}
              />
              <output aria-live="off">{slot.time}</output>
            </div>

            <div className="below">
              <Moment slot={slot} unpaid={emergency} />
              <section className="result">
                <h2>By the end of the day</h2>
                <dl>
                  <div>
                    <dt>Time over the limit</dt>
                    <dd>{timeOver(run.summary)}</dd>
                  </div>
                  <div>
                    <dt>Paid to device owners</dt>
                    <dd>{run.summary.cost_gbp ? pounds(run.summary.cost_gbp) : 'Nothing'}</dd>
                  </div>
                  {run.summary.mode && (
                    <div>
                      <dt>Mode</dt>
                      <dd>{emergency ? 'Emergency' : 'Incentive'}</dd>
                    </div>
                  )}
                  {run.summary.missed > 0 && (
                    <div>
                      <dt>Requests not answered</dt>
                      <dd>
                        {run.summary.missed} of {run.summary.asked}
                      </dd>
                    </div>
                  )}
                  <div>
                    <dt>Carbon</dt>
                    <dd>{carbon(run.summary.carbon_kg)}</dd>
                  </div>
                </dl>
                <p>
                  <strong>Real:</strong> national demand, scaled down to one feeder, and carbon
                  intensity. <strong>Simulated:</strong> the feeder, the {run.summary.fleet} devices,
                  their prices and whether they respond.
                </p>
              </section>
            </div>

            <Agents run={run} at={at} reworded={reworded} />
            <ActivityLog run={run} at={at} />
          </div>

          {days && (
            <History
              days={days}
              source={source}
              settings={settings}
              ready={!loading}
              onOpen={openDay}
            />
          )}

          <form onSubmit={(event) => event.preventDefault()}>
            <h2>Change the plan</h2>
            <label>
              Data
              <select value={source} onChange={changeSource}>
                <option value="recorded">Recorded days</option>
                <option value="live">Latest week</option>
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
            <label>
              Mode
              <select value={settings.mode} onChange={set('mode')}>
                <option value="auto">Automatic</option>
                <option value="incentive">Incentive, paid</option>
                <option value="emergency">Emergency, unpaid</option>
              </select>
            </label>
            <button
              type="button"
              onClick={() => setSettings((s) => ({ ...s, seed: (s.seed % 9999) + 1 }))}
            >
              Try another street
            </button>
            <p>
              Automatic turns to emergency mode when the forecast is {number(run.emergency_kw)} kW or
              more over the limit. Emergency mode calls the fastest devices first and pays nobody.
            </p>
          </form>

          <div className="notes">
            {test && (
              <section>
                <h2>How good is the forecast?</h2>
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Average error, {test.days} days</th>
                      <th scope="col">Next half hour</th>
                      <th scope="col">Evening, from {test.issued}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {test.models.map((m) => (
                      <tr key={m.model} className={m.used ? 'used' : undefined}>
                        <th scope="row">
                          {m.model}
                          {m.used && ' (used)'}
                        </th>
                        <td>{m.next_half_hour_pct.toFixed(1)}%</td>
                        <td>{m.plan_pct.toFixed(1)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}
            <details>
              <summary>Every half hour as a table</summary>
              <div className="scroll">
                <table>
                  <caption>Times are UTC. Power is in kW. Bold rows went over the limit.</caption>
                  <thead>
                    <tr>
                      <th scope="col">Time</th>
                      <th scope="col">Forecast</th>
                      <th scope="col">Load</th>
                      <th scope="col">Taken off</th>
                      <th scope="col">After</th>
                    </tr>
                  </thead>
                  <tbody>
                    {run.slots.map((s) => (
                      <tr key={s.time} className={s.after_kw > run.limit_kw ? 'used' : undefined}>
                        <th scope="row">{s.time}</th>
                        <td>{s.forecast_kw === null ? '–' : number(s.forecast_kw)}</td>
                        <td>{number(s.load_kw)}</td>
                        <td>{s.removed_kw ? number(s.removed_kw) : '–'}</td>
                        <td>{number(s.after_kw)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </div>
        </>
      )}

      <footer>
        Contains BMRS data © Elexon Limited copyright and database right 2026 (
        <a href="https://www.elexon.co.uk/data/balancing-mechanism-reporting-agent/copyright-licence-bmrs-data/">
          licence
        </a>
        ). Carbon intensity from the <a href="https://carbonintensity.org.uk/">Carbon Intensity API</a>{' '}
        by NESO (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>).{' '}
        <a href="https://github.com/alexsukhin/grid-flex-agent-demo">Source code</a>
      </footer>
    </div>
  );
}
