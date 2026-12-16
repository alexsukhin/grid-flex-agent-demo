import { Building } from './buildings.jsx';

const AGENTS = [
  ['prediction', 'Prediction agent', Forecast],
  ['optimisation', 'Optimisation agent', Chosen],
  ['dispatch', 'Dispatch agent', Messages],
];
const FIRST = 20;

/** The forecast against the limit, with the real load drawn as far as the replay has reached. */
function Forecast({ run, at }) {
  const x = (i) => ((i - FIRST) / (47 - FIRST)) * 240;
  const y = (kw) => 62 - ((kw - 11_500) / 5_500) * 54;
  const line = (key, last) =>
    run.slots
      .map((s, i) => [i, s[key]])
      .filter(([i, kw]) => i >= FIRST && i <= last && kw !== null)
      .map(([i, kw], n) => `${n ? 'L' : 'M'}${x(i).toFixed(1)} ${Math.min(66, y(kw)).toFixed(1)}`)
      .join('');
  return (
    <svg viewBox="0 0 240 68" aria-hidden="true">
      <path className="limit" d={`M0 ${y(run.limit_kw)}H240`} />
      <path className="real" d={line('load_kw', at)} />
      {at >= 28 && <path className="guess" d={line('forecast_kw', 47)} />}
    </svg>
  );
}

/** How many devices of each kind were chosen. */
function Chosen({ run, at }) {
  const ids = new Set(run.slots.flatMap((s) => s.uses.map((use) => use.id)));
  const counts = {};
  for (const device of run.fleet) if (ids.has(device.id)) counts[device.kind] = (counts[device.kind] ?? 0) + 1;
  const kinds = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  return (
    <svg viewBox="0 0 240 68" aria-hidden="true">
      <path className="ground" d="M0 63H240" />
      {at >= 28 &&
        kinds.slice(0, 4).map(([kind, n], i) => (
          <g key={kind} transform={`translate(${i * 60} 12) scale(0.85)`}>
            <Building kind={kind} index={i} />
            <text x="24" y="4" textAnchor="middle">
              {n}
            </text>
          </g>
        ))}
    </svg>
  );
}

/** The three messages, filled in once they have been sent. */
function Messages({ run, at }) {
  return (
    <svg viewBox="0 0 240 68" aria-hidden="true">
      <path className="thread" d="M30 26H210" />
      {['discover', 'confirm', 'status'].map((action, i) => {
        const entry = run.log.find((e) => e.action === `${action}_sent`);
        return (
          <g key={action} transform={`translate(${30 + i * 90} 26)`}>
            <path className={entry && entry.slot <= at ? 'letter sent' : 'letter'} d="M-18-12H18V12H-18Z" />
            <path className="flap" d="m-18-12 18 13 18-13" />
            <text y="35" textAnchor="middle">
              {action[0].toUpperCase() + action.slice(1)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

/** What each agent did and decided, up to the moment on screen. */
export default function Agents({ run, at, reworded }) {
  return (
    <section className="agents">
      <div className="intro">
        <h2>What the agents did</h2>
        <p>
          Three programs work in turn. One forecasts, one optimises and one sends messages. None of
          them is a language model.
          {reworded?.some(Boolean) && (
            <strong> Their notes below were reworded by a language model.</strong>
          )}
        </p>
      </div>
      <div className="trio">
        {AGENTS.map(([key, name, Picture]) => {
          const seen = run.log.filter((e) => e.agent === key && e.slot <= at);
          const latest = seen.at(-1);
          const warnings = seen.filter((e) => e.warning && key === 'optimisation');
          return (
            <article key={key} className={key}>
              <Picture run={run} at={at} />
              <h3>{name}</h3>
              {run.steps.map(
                (step, i) =>
                  step.agent === key && (
                    <p key={step.label}>
                      <b>{step.label}.</b>{' '}
                      {step.slot > at ? step.waiting : (reworded?.[i] ?? step.text)}
                    </p>
                  ),
              )}
              {warnings.map((e) => (
                <p key={e.action}>
                  <b>Warning.</b> {e.text}
                </p>
              ))}
              {latest && (
                <p className="latest">
                  <b>{latest.time}</b> {latest.text}
                </p>
              )}
            </article>
          );
        })}
      </div>
    </section>
  );
}
