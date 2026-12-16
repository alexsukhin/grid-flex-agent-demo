export const number = (value) => Math.round(value).toLocaleString('en-GB');

export const pounds = (value) =>
  value.toLocaleString('en-GB', {
    style: 'currency',
    currency: 'GBP',
    maximumFractionDigits: value >= 100 ? 0 : 2,
    minimumFractionDigits: value >= 100 ? 0 : 2,
  });

export const dayName = (date, options = { weekday: 'long', day: 'numeric', month: 'long' }) =>
  new Date(`${date}T12:00:00Z`).toLocaleDateString('en-GB', { ...options, timeZone: 'UTC' });

export function carbon(kg) {
  if (Math.abs(kg) < 0.5) return 'No change';
  return `${number(Math.abs(kg))} kg ${kg < 0 ? 'less' : 'more'}`;
}
