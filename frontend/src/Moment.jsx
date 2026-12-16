import { carbon, number, pounds } from './format.js';

const KINDS = {
  cold_store: ['Cold stores', 'paused'],
  ev: ['EV chargers', 'paused'],
  heat_pump: ['Heat pumps', 'paused'],
  battery: ['Home batteries', 'feeding in'],
  generator: ['Diesel generators', 'running'],
};

/** Who was asked to help in the half hour on screen, grouped by kind. */
export default function Moment({ slot, unpaid }) {
  const price = (gbp) => (unpaid ? 'Unpaid' : pounds(gbp));
  const groups = Object.entries(KINDS)
    .map(([kind, [name, verb]]) => {
      const uses = slot.uses.filter((use) => use.kind === kind);
      const sum = (key) => uses.reduce((total, use) => total + use[key], 0);
      return {
        kind,
        name,
        verb,
        uses,
        kw: uses.reduce((total, use) => total + (use.responded ? use.kw : 0), 0),
        cost: sum('cost_gbp'),
        missed: uses.filter((use) => !use.responded),
      };
    })
    .filter((group) => group.uses.length);

  return (
    <section className="moment">
      <h2>Stepping in at {slot.time}</h2>
      {groups.length === 0 ? (
        <p>Nobody is called in this half hour.</p>
      ) : (
        <>
          <ul>
            {groups.map((group) => (
              <li key={group.kind}>
                <details>
                  <summary>
                    <b>{number(group.kw)} kW</b>
                    <span>
                      {group.name}, {group.verb}
                      <small>
                        {group.uses.map((use) => (
                          <i key={use.id} className={use.responded ? undefined : 'missed'}>
                            {use.name.split(', ')[1]}
                            {!use.responded && ' (no response)'}
                          </i>
                        ))}
                      </small>
                    </span>
                    <span>{price(group.cost)}</span>
                  </summary>
                  <table>
                    <tbody>
                      {group.uses.map((use) => (
                        <tr key={use.id}>
                          <th scope="row">{use.name.split(', ')[1]}</th>
                          <td>{use.kw} kW</td>
                          <td>{use.responded ? price(use.cost_gbp) : 'No response'}</td>
                          <td>{use.responded ? carbon(use.carbon_kg) : ''}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              </li>
            ))}
          </ul>
          <p className="key">
            <svg width="16" height="16" aria-hidden="true"><path d="M5 2v12M11 2v12" /></svg> paused
            <svg width="16" height="16" aria-hidden="true"><path d="M8 15V3M3 8l5-5 5 5" /></svg> feeding in
            <svg width="16" height="16" aria-hidden="true"><path d="m3 3 10 10m0-10L3 13" /></svg> no response
          </p>
        </>
      )}
    </section>
  );
}
