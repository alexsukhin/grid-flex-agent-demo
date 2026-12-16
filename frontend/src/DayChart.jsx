import { useEffect, useRef, useState } from 'react';
import { number } from './format.js';

const HEIGHT = 330;
const TOP = 26;
const BOTTOM = 30;
const STEP = 2000;

function useWidth() {
  const ref = useRef(null);
  const [width, setWidth] = useState(900);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

/** The stretches of the load line above the limit, cut exactly where it crosses. */
function stretchesOver(slots, limit) {
  const stretches = [];
  let current = null;
  slots.forEach((slot, i) => {
    const previous = slots[i - 1];
    const over = slot.load_kw > limit;
    const wasOver = previous && previous.load_kw > limit;
    if (previous && over !== wasOver) {
      const share = (limit - previous.load_kw) / (slot.load_kw - previous.load_kw);
      const crossing = [i - 1 + share, limit];
      if (over) current = [crossing];
      else {
        stretches.push([...current, crossing]);
        current = null;
      }
    }
    if (over) (current ??= []).push([i, slot.load_kw]);
  });
  if (current) stretches.push(current);
  return stretches;
}

export default function DayChart({ run, at, onMove }) {
  const [ref, width] = useWidth();
  const { slots, limit_kw: limit } = run;
  const left = 52;
  const plot = Math.max(120, width - left - 8);

  const values = slots.flatMap((s) => [s.load_kw, s.after_kw, s.forecast_kw ?? s.load_kw]);
  const low = Math.floor(Math.min(...values) / STEP) * STEP;
  const high = Math.ceil((Math.max(...values, limit) + 200) / STEP) * STEP;
  const x = (i) => left + (i / (slots.length - 1)) * plot;
  const y = (kw) => TOP + ((high - kw) / (high - low)) * (HEIGHT - TOP - BOTTOM);
  const path = (points) =>
    points.map(([i, kw], n) => `${n ? 'L' : 'M'}${x(i).toFixed(1)} ${y(kw).toFixed(1)}`).join('');

  const load = slots.map((s, i) => [i, s.load_kw]);
  const after = slots.map((s, i) => [i, s.after_kw]);
  const forecast = slots.flatMap((s, i) => (s.forecast_kw === null ? [] : [[i, s.forecast_kw]]));
  const helped = slots.flatMap((s, i) => (s.removed_kw > 0 ? [i] : []));
  const helpedPath = helped.length
    ? after.slice(Math.max(0, helped[0] - 1), helped.at(-1) + 2)
    : [];
  const ticks = [];
  for (let kw = low; kw <= high; kw += STEP) ticks.push(kw);
  const hours = width < 560 ? [0, 12, 24, 36] : [0, 6, 12, 18, 24, 30, 36, 42];
  const now = slots[at];

  const move = (event) => {
    if (event.type === 'pointermove' && event.pointerType !== 'mouse' && !event.buttons) return;
    const box = ref.current.getBoundingClientRect();
    const i = Math.round(((event.clientX - box.left - left) / plot) * (slots.length - 1));
    onMove(Math.min(slots.length - 1, Math.max(0, i)));
  };

  return (
    <figure className="chart" ref={ref}>
      <figcaption>
        <span className="key load">Load without help</span>
        <span className="key over">Over the limit</span>
        <span className="key after">Load after devices respond</span>
        <span className="key forecast">Forecast made at {run.issued}</span>
      </figcaption>
      <svg
        width={width}
        height={HEIGHT}
        aria-hidden="true"
        onPointerDown={move}
        onPointerMove={move}
      >
        {ticks.map((kw) => (
          <g key={kw}>
            <line className="grid" x1={left} x2={left + plot} y1={y(kw)} y2={y(kw)} />
            <text x={left - 10} y={y(kw) + 4} textAnchor="end">
              {number(kw)}
            </text>
          </g>
        ))}
        <text x={left - 10} y={12} textAnchor="end">
          kW
        </text>
        {hours.map((i) => (
          <text key={i} x={x(i)} y={HEIGHT - 8} textAnchor={i ? 'middle' : 'start'}>
            {slots[i].time}
          </text>
        ))}

        {helped.length > 0 && (
          <path className="removed" d={`${path(load)}${path([...after].reverse()).replace('M', 'L')}Z`} />
        )}
        <line className="limit" x1={left} x2={left + plot} y1={y(limit)} y2={y(limit)} />
        <text className="limit-name" x={left + 6} y={y(limit) - 8}>
          Feeder limit, {number(limit)} kW
        </text>
        <path className="forecast" d={path(forecast)} />
        <path className="load" d={path(load)} />
        {helpedPath.length > 0 && <path className="after" d={path(helpedPath)} />}
        {stretchesOver(slots, limit).map((points) => (
          <path key={points[0][0]} className="over" d={path(points)} />
        ))}

        <line className="cursor" x1={x(at)} x2={x(at)} y1={TOP} y2={HEIGHT - BOTTOM} />
        <circle className={now.load_kw > limit ? 'dot over' : 'dot load'} cx={x(at)} cy={y(now.load_kw)} r="5" />
        {now.removed_kw > 0 && <circle className="dot after" cx={x(at)} cy={y(now.after_kw)} r="5" />}
      </svg>
      <input
        type="range"
        min="0"
        max={slots.length - 1}
        value={at}
        onChange={(event) => onMove(Number(event.target.value))}
        style={{ marginLeft: left - 10, width: plot + 20 }}
        aria-label="Time of day"
        aria-valuetext={`${now.time}, ${number(now.load_kw)} kW`}
      />
    </figure>
  );
}
