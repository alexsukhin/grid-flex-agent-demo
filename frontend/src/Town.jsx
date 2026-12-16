import { useMemo } from 'react';
import { Building, Substation, Windows } from './buildings.jsx';
import { number } from './format.js';
import { isDay, skyAt } from './sky.js';
import { useWidth } from './useWidth.js';

/** Mix the kinds together so the streets look lived in. The order is fixed for a fleet. */
function shuffled(fleet) {
  const key = (id) => {
    const hash = [...id].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 16777619), 2166136261);
    return Math.imul(hash ^ (hash >>> 15), 2246822519) >>> 0;
  };
  return [...fleet].sort((a, b) => key(a.id) - key(b.id));
}

const FEEDS_IN = new Set(['battery', 'generator']);

/** Above a building that was asked: an arrow feeds power in, two bars pause, a cross is no reply. */
function Mark({ use }) {
  if (!use.responded) return <path d="m26-14 12 12m0-12-12 12" className="mark missed" />;
  if (FEEDS_IN.has(use.kind)) return <path d="M32 4v-19m-8 8 8-8 8 8" className="mark" />;
  return <path d="M27-13V1M37-13V1" className="mark" />;
}

export default function Town({ run, at }) {
  const [ref, width] = useWidth(640);
  const slot = run.slots[at];
  const streets = useMemo(() => shuffled(run.fleet), [run.fleet]);
  const uses = new Map(slot.uses.map((use) => [use.id, use]));

  const phone = width < 500;
  const columns = phone ? 8 : 10;
  const inset = phone ? 44 : 100;
  const unit = (width - inset - (phone ? 8 : 20)) / columns;
  const scale = Math.min(0.95, unit / 72);
  const rows = Math.ceil(streets.length / columns);
  const first = phone ? 158 : 186;
  const gap = phone ? 60 * scale + 25 : (540 - 26 - first) / (rows - 1);
  const base = (row) => first + row * gap;
  const height = base(rows - 1) + 26;
  const trunk = phone ? 20 : 44;

  const { sky, hill } = skyAt(at);
  const dark = !isDay(at);
  const over = slot.after_kw > run.limit_kw;
  const held = !over && slot.load_kw > run.limit_kw;
  const share = dark ? ((at + 15) % 48) / 31 : (at - 16) / 17;
  const speed = Math.max(0.5, 3 - (slot.after_kw - 8000) / 3000);
  const station = phone ? 0.5 : 0.95;

  return (
    <figure
      className={`town ${dark ? 'dark' : 'light'}`}
      style={{ '--sky': sky, '--hill': hill, '--speed': `${speed.toFixed(1)}s` }}
      ref={ref}
    >
      <svg width={width} height={height} aria-hidden="true">
        <circle
          className={dark ? 'moon' : 'sun'}
          r={phone ? 15 : 22}
          cx={width * (phone ? 0.66 + 0.27 * share : 0.42 + 0.5 * share)}
          cy={(phone ? 92 : 112) - Math.sin(Math.PI * share) * 58}
        />
        {Array.from({ length: rows }, (_, row) => {
          const y = base(row) - 30 * scale;
          const bend = (row % 2 ? -1 : 1) * (phone ? 5 : 9);
          return (
            <path
              key={row}
              className="hill"
              style={{ '--depth': `${Math.round((row / rows) * 34)}%` }}
              d={`M0 ${y + bend}C${width * 0.3} ${y - bend * 1.6} ${width * 0.65} ${y + bend * 1.6} ${width} ${y - bend}V${height}H0Z`}
            />
          );
        })}
        <g className={over ? 'cable over' : 'cable'}>
          {Array.from({ length: rows }, (_, row) => {
            const last = Math.min(columns, streets.length - row * columns) - 0.5;
            const d = `M${trunk} ${first - 4}V${base(row) + 9}H${inset + last * unit}`;
            return (
              <g key={row}>
                <path className="wire" d={d} />
                <path className="flow" d={d} />
              </g>
            );
          })}
        </g>
        <g transform={`translate(${trunk - 23 * station} ${first - 60 * station}) scale(${station})`}>
          <Substation />
        </g>
        {streets.map((device, i) => {
          const use = uses.get(device.id);
          const state = !use ? '' : use.responded ? 'helping' : 'missed';
          const x = inset + ((i % columns) + 0.5) * unit;
          const y = base(Math.floor(i / columns));
          return (
            <g key={device.id}>
              <path className={`drop ${state}`} d={`M${x} ${y + 9}V${y}`} />
              <g transform={`translate(${x - 32 * scale} ${y - 60 * scale}) scale(${scale})`}>
                <rect className={`plot ${state}`} x="-3" y="-20" width="70" height="80" />
                <Building kind={device.kind} index={i} />
                <Windows kind={device.kind} index={i} dark={dark} />
                {use && <Mark use={use} />}
              </g>
            </g>
          );
        })}
      </svg>
      <figcaption>
        <strong>{slot.time}</strong>
        <span>
          {over
            ? `${number(slot.after_kw - run.limit_kw)} kW over the limit`
            : held
              ? 'Held under the limit'
              : 'Under the limit'}
        </span>
      </figcaption>
    </figure>
  );
}
