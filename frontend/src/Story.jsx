import { carbon, number, pounds } from './format.js';

/** The day in one sentence: the problem, who stepped in, and the result. */
export default function Story({ run }) {
  const { summary: s, limit_kw: limit } = run;
  const count = (n) => `${n}\u00a0${n === 1 ? 'device' : 'devices'}`;
  if (!s.over_before) {
    return (
      <h1>
        A quiet day. The peak stays {number(limit - s.peak_kw)}&nbsp;kW under the limit
        {s.helped > 0 && `, so the ${count(s.helped)} called in were not needed`}.
      </h1>
    );
  }
  const people = count(s.helped);
  const step = s.helped === 1 ? 'steps in and holds' : 'step in and hold';
  return (
    <h1>
      Demand heads <em>{number(s.peak_kw - limit)}&nbsp;kW over</em> the limit.{' '}
      <span>
        {!s.asked && 'The forecast missed it, so nobody is called.'}
        {s.asked > 0 && !s.helped && 'None of the devices called respond.'}
        {s.helped > 0 && !s.over_after && `${people} ${step} it under${s.mode === 'emergency' ? '. In an emergency, nobody is paid' : `, for ${pounds(s.cost_gbp)} and ${carbon(s.carbon_kg).replaceAll(' ', '\u00a0')} carbon`}.`}
        {s.helped > 0 &&
          s.over_after > 0 &&
          `${people} ${s.helped === 1 ? 'steps' : 'step'} in, and the worst is now ${number(s.worst_after_kw)} kW over.`}
      </span>
    </h1>
  );
}
