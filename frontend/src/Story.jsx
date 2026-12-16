import { carbon, number, pounds } from './format.js';

/** The day in one sentence: the problem, who stepped in, and the result. */
export default function Story({ run }) {
  const { summary: s, limit_kw: limit } = run;
  const people = `${s.devices}\u00a0${s.devices === 1 ? 'device' : 'devices'}`;
  if (!s.over_before) {
    return (
      <h1>
        A quiet evening. <span>The peak stays {number(limit - s.peak_kw)} kW under the limit.</span>
      </h1>
    );
  }
  return (
    <h1>
      Demand heads <em>{number(s.peak_kw - limit)}&nbsp;kW over</em> the limit.{' '}
      <span>
        {!s.asked && 'The forecast missed it, so nobody is called.'}
        {s.asked > 0 && !s.over_after && `${people} step in and hold it under, for ${pounds(s.cost_gbp)} and ${carbon(s.carbon_kg).replaceAll(' ', '\u00a0')} carbon.`}
        {s.asked > 0 &&
          s.over_after > 0 &&
          `${people} step in, and the worst is now ${number(s.worst_after_kw)} kW over.`}
      </span>
    </h1>
  );
}
