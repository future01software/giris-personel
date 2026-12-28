import { autoFormatTypedDate, formatDateForInput, parseTypedDate } from './dates';

const typeText = (keys, start = '') =>
  [...keys].reduce((text, key) => autoFormatTypedDate(text + key, text), start);

describe('parseTypedDate', () => {
  test.each([
    ['05.03.2026', '2026-03-05'],
    ['5.3.2026', '2026-03-05'],
    ['05/03/2026', '2026-03-05'],
    ['05-03-2026', '2026-03-05'],
    ['05032026', '2026-03-05'],
    ['2026-03-05', '2026-03-05'],
    ['29.02.2028', '2028-02-29'],
  ])('accepts %s', (text, expected) => expect(parseTypedDate(text)).toBe(expected));

  test.each(['', '05.03', '05.03.20', '31.02.2026', '29.02.2026', '05.13.2026', '00.01.2026', '05.03.0026', 'abc'])(
    'rejects %p',
    (text) => expect(parseTypedDate(text)).toBe('')
  );

  test('accepts a two-digit year only when asked to', () => {
    expect(parseTypedDate('5.3.26', { allowShortYear: true })).toBe('2026-03-05');
  });
});

describe('autoFormatTypedDate', () => {
  test.each([
    ['05032026', '05.03.2026'],
    ['05.03.2026', '05.03.2026'],
    ['5.3.2026', '05.03.2026'],
    ['05/03/2026', '05.03.2026'],
  ])('typing %s gives a valid date', (keys, expected) => expect(typeText(keys)).toBe(expected));

  test('turns a pasted year-first date around', () => {
    expect(autoFormatTypedDate('2026-03-05', '')).toBe('05.03.2026');
  });

  test('does not put a dot back while deleting', () => {
    expect(autoFormatTypedDate('05.03', '05.03.')).toBe('05.03');
    expect(typeText('2', '05.03')).toBe('05.03.2');
  });
});

test('formatDateForInput shows day first', () => {
  expect(formatDateForInput('2026-03-05')).toBe('05.03.2026');
  expect(formatDateForInput('')).toBe('');
});
