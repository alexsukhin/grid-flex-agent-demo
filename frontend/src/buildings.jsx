// Every building is drawn in a box 64 wide and 60 high, standing on y = 60.
const WALLS = ['#fbeccb', '#f0bd5b', '#dbe7d8', '#8fc0c6'];
const ROOFS = ['#70463a', '#2c5156', '#a35c3c'];
const INK = '#16302f';

function House({ wall, roof, shift = 0 }) {
  return (
    <g transform={`translate(${shift} 0)`}>
      <rect x="8" y="30" width="34" height="30" fill={wall} />
      <rect x="34" y="13" width="5" height="11" fill={roof} />
      <path d="M3 31 25 11 47 31Z" fill={roof} />
      <rect x="22" y="46" width="7" height="14" fill={roof} />
    </g>
  );
}

const SHAPES = {
  battery: (c) => (
    <>
      <House {...c} />
      <path d="M50 34h5v3h4v23H46V37h4Z" fill="#fffaf0" />
      <path d="M49 43h7M49 48.500h7M49 54h7" stroke={INK} strokeWidth="3" />
    </>
  ),
  ev: (c) => (
    <>
      <House {...c} shift={-5} />
      <path d="M38 57v-8l5-1 4-7h9l5 8v8Z" fill={c.roof === '#2c5156' ? '#d9573c' : '#2c7f8c'} />
      <path d="m46 48 3-4h5l3 4Z" fill="#e6f1ee" />
      <circle cx="44" cy="56.500" r="4" fill={INK} />
      <circle cx="56" cy="56.500" r="4" fill={INK} />
    </>
  ),
  heat_pump: (c) => (
    <>
      <rect x="4" y="22" width="40" height="38" fill={c.wall} />
      <rect x="1" y="17" width="46" height="6" fill={c.roof} />
      <rect x="20" y="47" width="8" height="13" fill={c.roof} />
      <rect x="46" y="42" width="17" height="18" fill="#fffaf0" />
      <circle cx="54.500" cy="51" r="6" fill={INK} />
      <path d="M54.500 47v8M50.500 51h8" stroke="#fffaf0" strokeWidth="2" />
    </>
  ),
  cold_store: () => (
    <>
      <path d="M1 60V27l31-9 31 9v33Z" fill="#e3eeeb" />
      <path d="m1 27 31-9 31 9v6l-31-9-31 9Z" fill="#3c8592" />
      <path d="M11 60V41h18v19M35 60V41h18v19" fill="#3c8592" />
      <path d="M11 47h18M11 53h18M35 47h18M35 53h18" stroke="#e3eeeb" strokeWidth="1.500" />
    </>
  ),
  generator: () => (
    <>
      <rect x="44" y="16" width="6" height="20" fill="#4a5553" />
      <rect x="6" y="34" width="50" height="23" fill="#f0bd5b" />
      <rect x="10" y="57" width="42" height="3" fill={INK} />
      <path d="M13 40v11M19 40v11M25 40v11M31 40v11" stroke="#8a642a" strokeWidth="3" />
    </>
  ),
};

const WINDOWS = {
  battery: [[12, 35, 7, 7], [32, 35, 7, 7]],
  ev: [[7, 35, 7, 7], [27, 35, 7, 7]],
  heat_pump: [[9, 28, 8, 7], [30, 28, 8, 7], [9, 41, 8, 7], [32, 41, 8, 7]],
  cold_store: [],
  generator: [],
};

export function Building({ kind, index }) {
  return SHAPES[kind]({ wall: WALLS[index % WALLS.length], roof: ROOFS[index % ROOFS.length] });
}

export function Windows({ kind, index, dark }) {
  return WINDOWS[kind].map(([x, y, w, h], i) => (
    <rect
      key={`${x}-${y}`}
      x={x}
      y={y}
      width={w}
      height={h}
      fill={dark && (index * 7 + i * 3) % 4 ? '#ffd65c' : '#3f6b72'}
    />
  ));
}

export function Substation() {
  return (
    <g fill="none" stroke="#fffaf0" strokeWidth="3" strokeLinejoin="round">
      <path d="M8 60 20 4h6l12 56M12 42h22M16 26h14M6 14h34M3 24h40M13 42l19-16M33 42 15 26" />
      <path d="M50 36v-9M59 36v-9M68 36v-9" strokeWidth="4" />
      <rect x="44" y="36" width="30" height="24" fill="#fffaf0" stroke="none" />
      <path d="m61 38-10 12h7l-2 9 10-12h-7Z" fill={INK} stroke="none" />
    </g>
  );
}
