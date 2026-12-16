import { carbon, number, pounds } from './format.js';

/** Everything about the half hour the slider is on. */
export default function Moment({ run, slot }) {
  const gap = slot.after_kw - run.limit_kw;
  return (
    <section className="moment">
      <h2>At {slot.time}</h2>
      <dl>
        <div>
          <dt>Load without help</dt>
          <dd>
            {number(slot.load_kw)} <small>kW</small>
          </dd>
        </div>
        <div>
          <dt>Taken off by devices</dt>
          <dd>
            {number(slot.removed_kw)} <small>kW</small>
          </dd>
        </div>
        <div>
          <dt>{gap > 0 ? 'Still over the limit by' : 'Room left under the limit'}</dt>
          <dd className={gap > 0 ? 'bad' : undefined}>
            {number(Math.abs(gap))} <small>kW</small>
          </dd>
        </div>
        <div>
          <dt>National grid carbon</dt>
          <dd>
            {number(slot.grid_carbon)} <small>g/kWh</small>
          </dd>
        </div>
      </dl>
      {slot.uses.length === 0 ? (
        <p>No devices were asked to help in this half hour.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th scope="col">Asked to help</th>
              <th scope="col">Power</th>
              <th scope="col">Cost</th>
              <th scope="col">Carbon</th>
            </tr>
          </thead>
          <tbody>
            {slot.uses.map((use) => (
              <tr key={use.id}>
                <th scope="row">{use.name}</th>
                <td>
                  {use.kw} <small>kW</small>
                </td>
                {use.responded ? (
                  <>
                    <td>{pounds(use.cost_gbp)}</td>
                    <td>{carbon(use.carbon_kg)}</td>
                  </>
                ) : (
                  <td colSpan="2">Did not respond</td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
