const NAMES = { prediction: 'Prediction', optimisation: 'Optimisation', dispatch: 'Dispatch' };
const isMessage = (action) => /^(discover|confirm|status)_/.test(action);

/** Everything the agents wrote down, in order. Entries still to come are faded. */
export default function ActivityLog({ run, at }) {
  const warnings = run.log.filter((e) => e.warning).length;
  return (
    <details className="log">
      <summary>
        <h2>Activity log</h2>
        <span>
          {run.log.length} entries, {warnings || 'no'} {warnings === 1 ? 'warning' : 'warnings'}
        </span>
      </summary>
      <p>
        The agents wrote these as they ran. Times are the day's own, in UTC. Messages went to a{' '}
        {run.network}
        {run.network === 'local stand-in' && ' inside this program, not to a real network'}.
      </p>
      <ol>
        {run.log.map((e, i) => (
          <li key={i} className={e.slot > at ? 'later' : undefined}>
            <time>{e.time}</time>
            <b>{NAMES[e.agent]}</b>
            <div>
              {e.warning && <strong>Warning. </strong>}
              {e.text}
              {e.details && (
                <details>
                  <summary>{isMessage(e.action) ? 'Read the full message' : 'See the numbers'}</summary>
                  <pre tabIndex={0}>{JSON.stringify(e.details, null, 2)}</pre>
                </details>
              )}
            </div>
          </li>
        ))}
      </ol>
    </details>
  );
}
