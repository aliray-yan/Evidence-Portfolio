export const NO_DATA = 'Not enough data';

export function titleize(value) {
  return String(value ?? '')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function formatDate(value) {
  if (!value) return 'Never';
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  }).format(new Date(value));
}

export function numberCompact(value) {
  return new Intl.NumberFormat(undefined, { notation: 'compact' }).format(value ?? 0);
}

export function percent(value) {
  return value == null ? NO_DATA : `${Math.round(value)}%`;
}

export function duration(minutes) {
  if (minutes == null) return NO_DATA;
  if (minutes < 120) return `${Math.round(minutes)}m`;
  return minutes < 2880 ? `${Math.round(minutes / 60)}h` : `${Math.round(minutes / 1440)}d`;
}
