import { number } from './format.js';
import { useWidth } from './useWidth.js';

const LOW = 10_000;
const HIGH = 17_000;

/** Split a line wherever it crosses the limit, so each part can be drawn in its own colour. */
function split(points, limit) {
  const parts = [];
  points.forEach(([i, kw], n) => {
    const over = kw > limit;
    const part = parts.at(-1);
    if (!part) parts.push({ over, points: [[i, kw]] });
    else if (part.over === over) part.points.push([i, kw]);
    else {
      const [j, before] = points[n - 1];
      const crossing = [j + (limit - before) / (kw - before), limit];
      part.points.push(crossing);
      parts.push({ over, points: [crossing, [i, kw]] });
    }
  });
  return parts;
}

export default function DayChart({ run, at, first, onMove, playing }) {
  const [ref, width] = useWidth(600);
  const { slots, limit_kw: limit } = run;
  const last = slots.length - 1;
  const phone = width < 480;
  const height = phone ? 300 : 540;
  const left = phone ? 18 : 30;
  const right = phone ? 18 : 30;
  const top = phone ? 64 : 72;
  const bottom = 34;

  const high = Math.max(HIGH, ...slots.map((s) => s.load_kw + 300));
  const low = Math.min(LOW, ...slots.slice(first).map((s) => s.after_kw - 300));
  const x = (i) => left + ((i - first) / (last - first)) * (width - left - right);
  const y = (kw) => top + ((high - kw) / (high - low)) * (height - top - bottom);
  const path = (points) =>
    points.map(([i, kw], n) => `${n ? 'L' : 'M'}${x(i).toFixed(1)} ${y(kw).toFixed(1)}`).join('');

  const shown = slots.map((slot, i) => ({ ...slot, i })).slice(first);
  const load = shown.map((s) => [s.i, s.load_kw]);
  const after = shown.map((s) => [s.i, s.after_kw]);
  const forecast = shown.filter((s) => s.forecast_kw !== null).map((s) => [s.i, s.forecast_kw]);
  const parts = split(load, limit);
  const now = slots[at];
  const peak = shown.reduce((best, s) => (s.load_kw > best.load_kw ? s : best));
  const plan = 28;
  const seen = (i) => !playing || at >= i;

  const move = (event) => {
    if (event.type === 'pointermove' && !event.buttons) return;
    const box = event.currentTarget.getBoundingClientRect();
    const share = (event.clientX - box.left - left) / (width - left - right);
    onMove(Math.min(last, Math.max(first, Math.round(first + share * (last - first)))));
  };

  const drawing = (
    <>
      <path className="ground" d={`${path(after)}L${x(last)} ${height - bottom}L${x(first)} ${height - bottom}Z`} />
      <path className="removed" d={`${path(load)}${path([...after].reverse()).replace('M', 'L')}Z`} />
      {parts.map((part) => (
        <path key={part.points[0][0]} className={part.over ? 'load over' : 'load'} d={path(part.points)} />
      ))}
    </>
  );

  return (
    <figure className="chart" ref={ref}>
      <svg width={width} height={height} aria-hidden="true" onPointerDown={move} onPointerMove={move}>
        <clipPath id="so-far">
          <rect x="0" y="0" width={x(at)} height={height} />
        </clipPath>
        {playing ? (
          <>
            <g opacity="0.16">{drawing}</g>
            <g clipPath="url(#so-far)">{drawing}</g>
          </>
        ) : (
          drawing
        )}
        <line className="limit" x1="0" x2={width} y1={y(limit)} y2={y(limit)} />
        <text className="strong" x={left} y={y(limit) - 9}>
          Limit {number(limit)} kW
        </text>
        {seen(plan) && <path className="forecast" d={path(forecast)} />}
        <line className="plan" x1={x(plan)} x2={x(plan)} y1={y(limit) + 8} y2={height - bottom} />
        <path className="forecast" d={`M${left} 19h24`} />
        <text x={left + 31} y="24">
          Forecast
        </text>
        <rect className="removed" x={left + 108} y="12" width="14" height="14" />
        <text x={left + 129} y="24">
          Taken off by devices
        </text>
        {peak.load_kw > limit && seen(peak.i) && (
          <text className="strong over" x={x(peak.i)} y={Math.min(y(peak.load_kw), ...forecast.map(([, kw]) => y(kw))) - 14} textAnchor="middle">
            {number(peak.load_kw)} kW without help
          </text>
        )}
        <text className="inside" x={x(first) + 12} y={height - bottom - 10}>
          Load
        </text>
        {shown
          .filter((s) => s.i % (phone ? 6 : 4) === 0)
          .map((s) => (
            <text key={s.i} x={x(s.i)} y={height - 11} textAnchor="middle">
              {s.time}
            </text>
          ))}
        <line className="cursor" x1={x(at)} x2={x(at)} y1={y(now.after_kw)} y2={height - bottom} />
        {seen(plan + 3) && (
          <text className="inside halo" x={x(plan) + 7} y={height - bottom - 10}>
            Plan made
          </text>
        )}
        <circle className={now.load_kw > limit ? 'dot over' : 'dot'} cx={x(at)} cy={y(now.load_kw)} r="7" />
        {now.removed_kw > 0 && <circle className="dot help" cx={x(at)} cy={y(now.after_kw)} r="7" />}
      </svg>
    </figure>
  );
}
