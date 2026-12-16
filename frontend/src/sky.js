// A December day in Britain, by half hour. Sunset is just before 16:00.
const KEYS = [
  [0, '#173f45', '#115049'],
  [14, '#173f45', '#115049'],
  [17, '#f3b48f', '#33785a'],
  [20, '#a9dcd8', '#63aa69'],
  [28, '#b4ded0', '#63aa69'],
  [31, '#f6c681', '#4f945f'],
  [33, '#ea9468', '#2b7059'],
  [34, '#2f6d78', '#1d6152'],
  [37, '#173f45', '#115049'],
  [48, '#173f45', '#115049'],
];

const channels = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

function mix(a, b, share) {
  const [from, to] = [channels(a), channels(b)];
  return `rgb(${from.map((c, i) => Math.round(c + (to[i] - c) * share)).join(' ')})`;
}

export function skyAt(slot) {
  const next = KEYS.findIndex(([at]) => at > slot);
  const [a, b] = [KEYS[next - 1], KEYS[next]];
  const share = (slot - a[0]) / (b[0] - a[0]);
  return { sky: mix(a[1], b[1], share), hill: mix(a[2], b[2], share) };
}

export const isDay = (slot) => slot >= 16 && slot < 33;

/** The sky from one slot to another, used as the track of the time slider. */
export const strip = (first, last) =>
  `linear-gradient(90deg, ${Array.from({ length: last - first + 1 }, (_, i) => skyAt(first + i).sky).join(', ')})`;
