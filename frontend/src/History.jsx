import { useEffect, useState } from 'react';
import { get } from './api.js';
import { dayName, number, pounds } from './format.js';

const WIDEST = 1500; // kW over the limit that fills the bar

const hours = (halves) => (halves === 1 ? 'half an hour' : `${halves / 2} ${halves === 2 ? 'hour' : 'hours'}`);

function outcome(s) {
  if (!s.over_after) return 'Held under the limit';
  const left = `${number(s.worst_after_kw)} kW over for ${hours(s.over_after)}`;
  return s.asked ? `Still ${left}` : `Not forecast, so nobody was called. ${left}`;
}

function payment(s) {
  if (!s.asked) return 'Nothing paid';
  return s.mode === 'emergency' ? 'Emergency, unpaid' : `Incentive, ${pounds(s.cost_gbp)}`;
}

/** Every day that went over the limit, filled in one day at a time. */
export default function History({ days, source, settings, ready, onOpen }) {
  const { day: open, ...plan } = settings;
  const key = JSON.stringify([source, days, plan]);
  const [result, setResult] = useState({ key: null, rows: [], failed: false });
  const { rows, failed } = result.key === key ? result : { rows: [], failed: false };
  const done = rows.length === days.length;

  useEffect(() => {
    if (!ready || done || failed) return undefined;
    const control = new AbortController();
    (async () => {
      const found = [...rows];
      try {
        for (const day of [...days].reverse().slice(found.length)) {
          found.push(await get('summary', { source, ...plan, day }, control.signal));
          setResult({ key, rows: [...found], failed: false });
        }
      } catch (error) {
        if (error.name !== 'AbortError') setResult({ key, rows: found, failed: true });
      }
    })();
    return () => control.abort();
    // `key` stands for the days and settings. The rows are only a starting point.
  }, [key, ready, failed]);

  const overloads = rows.filter((s) => s.over_before);
  const still = overloads.filter((s) => s.over_after).length;
  return (
    <section className="history">
      <h2>Past overloads</h2>
      <p role="status">
        {failed
          ? 'The history could not be finished.'
          : done
            ? `${overloads.length} of ${days.length} days would have gone over the limit without help. ${overloads.length - still} were held under it, and ${still} still went over.`
            : `Planning each day, ${rows.length} of ${days.length} done.`}
      </p>
      {failed && (
        <button type="button" onClick={() => setResult({ key, rows, failed: false })}>
          Try again
        </button>
      )}
      <ul>
        {overloads.map((s) => {
          const over = s.peak_kw - s.limit_kw;
          const share = (kw) => `${Math.min(100, (kw / WIDEST) * 100)}%`;
          return (
            <li key={s.date}>
              <button
                type="button"
                onClick={() => onOpen(s.date)}
                aria-current={s.date === open ? 'true' : undefined}
              >
                <b>{dayName(s.date, { weekday: 'short', day: 'numeric', month: 'short' })}</b>
                <span className="size">
                  <span className="track" aria-hidden="true">
                    <i style={{ width: share(over) }} />
                    <i className="left" style={{ width: share(s.worst_after_kw) }} />
                  </span>
                  {s.severity[0].toUpperCase() + s.severity.slice(1)}, {number(over)} kW over
                </span>
                <span className={s.over_after ? 'bad' : undefined}>{outcome(s)}</span>
                <span>{payment(s)}</span>
              </button>
            </li>
          );
        })}
      </ul>
      <p>
        Choose a day to open it. Green is the overload that was dealt with and red is what was left
        at the worst moment. Minor is under 500 kW, moderate is under 1,000 kW, and severe is
        anything more.
      </p>
    </section>
  );
}
