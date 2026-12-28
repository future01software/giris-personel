const shiftDateYear = (value, amount) => {
  if (!value) return '';
  const [year, month, day] = String(value).slice(0, 10).split('-').map(Number);
  if (!year || !month || !day) return value;

  const targetYear = year + amount;
  const lastDayOfMonth = new Date(targetYear, month, 0).getDate();
  const safeDay = Math.min(day, lastDayOfMonth);

  return [
    String(targetYear).padStart(4, '0'),
    String(month).padStart(2, '0'),
    String(safeDay).padStart(2, '0'),
  ].join('-');
};

export const addOneYear = (value) => shiftDateYear(value, 1);
export const subtractOneYear = (value) => shiftDateYear(value, -1);

const toIsoDate = (year, month, day) => {
  if (year < 1900 || year > 2100 || month < 1 || month > 12 || day < 1) return '';
  if (day > new Date(year, month, 0).getDate()) return '';
  return [
    String(year).padStart(4, '0'),
    String(month).padStart(2, '0'),
    String(day).padStart(2, '0'),
  ].join('-');
};

/**
 * Converts typed text to YYYY-MM-DD, or '' when it is not a real date.
 * Accepts 5.3.2026, 05/03/2026, 05-03-2026, 05032026 and 2026-03-05.
 * Two-digit years (5.3.26) are only accepted with allowShortYear, because
 * "05.03.20" is also what a half-typed "05.03.2026" looks like.
 */
export const parseTypedDate = (text, { allowShortYear = false } = {}) => {
  const value = String(text || '').trim();

  let match = value.match(/^(\d{4})[-./](\d{1,2})[-./](\d{1,2})$/);
  if (match) return toIsoDate(Number(match[1]), Number(match[2]), Number(match[3]));

  match =
    value.match(/^(\d{1,2})[-./\s](\d{1,2})[-./\s](\d{4}|\d{2})$/) ||
    value.match(/^(\d{2})(\d{2})(\d{4})$/);
  if (!match) return '';
  if (match[3].length === 2 && !allowShortYear) return '';

  const year = match[3].length === 2 ? 2000 + Number(match[3]) : Number(match[3]);
  return toIsoDate(year, Number(match[2]), Number(match[1]));
};

/** Shows a YYYY-MM-DD value as dd.mm.yyyy. */
export const formatDateForInput = (value) => {
  if (!value) return '';
  const match = String(value).match(/^(\d{4})-(\d{2})-(\d{2})$/);
  return match ? `${match[3]}.${match[2]}.${match[1]}` : String(value);
};

/** Adds the dots while the user types digits; leaves the text alone while deleting. */
export const autoFormatTypedDate = (next, previous = '') => {
  if (next.length <= previous.length) return next;
  const pasted = parseTypedDate(next);
  if (pasted) return formatDateForInput(pasted);
  // Year-first text (2026-03-...) must not be split as day/month.
  if (/^\d{4}[-./]/.test(next)) return next;

  return next
    .replace(/[^\d./-]/g, '')
    .replace(/[./-]+/g, '.')
    .replace(/^\./, '')
    .replace(/^(\d{2})(\d)/, '$1.$2')
    .replace(/^(\d{1,2}\.\d{2})(\d)/, '$1.$2')
    .replace(/^(\d{2}|\d{1,2}\.\d{2})$/, '$1.')
    .slice(0, 10);
};
