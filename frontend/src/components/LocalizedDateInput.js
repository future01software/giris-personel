import React, { useEffect, useRef, useState } from 'react';
import { CalendarDays } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { autoFormatTypedDate, formatDateForInput, parseTypedDate } from '../utils/dates';

/**
 * Reports the first half-typed or impossible date inside `root`, so a save button
 * outside a <form> cannot silently store the previous date. Returns true when all are fine.
 */
export const reportDateValidity = (root = document) => {
  const invalid = root.querySelector('input[data-typed-date]:invalid');
  if (!invalid) return true;
  invalid.reportValidity();
  return false;
};

/**
 * Date field that can be typed (dd.mm.yyyy) or picked from the native calendar.
 * `value` and `onChange` use YYYY-MM-DD. With allowEmpty={false} an emptied field
 * goes back to its last value on blur.
 */
const LocalizedDateInput = ({
  className = '',
  value = '',
  onChange,
  disabled = false,
  allowEmpty = true,
  'aria-label': ariaLabel,
  ...props
}) => {
  const { t } = useTranslation();
  const textRef = useRef(null);
  const pickerRef = useRef(null);
  const [text, setText] = useState(() => formatDateForInput(value));

  useEffect(() => {
    setText((current) => (value && parseTypedDate(current) === value ? current : formatDateForInput(value)));
  }, [value]);

  const incomplete = text !== '' && text !== formatDateForInput(value) && !parseTypedDate(text);
  useEffect(() => {
    textRef.current?.setCustomValidity(incomplete ? t('invalidDate') : '');
  }, [incomplete, t]);

  const emit = (next) => {
    if (next !== value) onChange?.({ target: { value: next } });
  };

  const handleTyping = (event) => {
    const { value: raw, selectionStart } = event.target;
    // Only add dots at the end of the text; otherwise the caret would jump while editing.
    const next = selectionStart === raw.length ? autoFormatTypedDate(raw, text) : raw;
    setText(next);
    const parsed = parseTypedDate(next);
    if (parsed) emit(parsed);
    else if (next === '' && allowEmpty) emit('');
  };

  const commit = () => {
    if (text === '') {
      if (!allowEmpty) setText(formatDateForInput(value));
      return;
    }
    const parsed = parseTypedDate(text, { allowShortYear: true });
    if (parsed) {
      setText(formatDateForInput(parsed));
      emit(parsed);
    }
  };

  const openPicker = () => {
    if (disabled || !pickerRef.current) return;

    pickerRef.current.focus({ preventScroll: true });
    if (typeof pickerRef.current.showPicker === 'function') {
      try {
        pickerRef.current.showPicker();
        return;
      } catch {
        // Older mobile browsers can reject showPicker; fall back to a native click.
      }
    }
    pickerRef.current.click();
  };

  const handlePick = (event) => {
    const picked = event.target.value;
    if (!picked && !allowEmpty) return;
    setText(formatDateForInput(picked));
    emit(picked);
  };

  return (
    <span className="relative block w-full min-w-[170px]">
      <input
        ref={pickerRef}
        type="date"
        lang="tr-TR"
        value={/^\d{4}-\d{2}-\d{2}$/.test(value) ? value : ''}
        onChange={handlePick}
        disabled={disabled}
        tabIndex={-1}
        aria-hidden="true"
        className="pointer-events-none absolute bottom-0 right-0 h-px w-px opacity-0"
      />
      <span
        className={`flex h-11 w-full items-center justify-between gap-3 rounded-xl px-3 text-sm transition-colors focus-within:ring-2 focus-within:ring-blue-500/20 ${
          disabled ? 'cursor-not-allowed opacity-60' : ''
        } ${className} ${incomplete ? '!border-red-500' : ''}`}
      >
        <input
          {...props}
          ref={textRef}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          data-typed-date=""
          value={text}
          onChange={handleTyping}
          onBlur={commit}
          onKeyDown={(event) => {
            if (event.key === 'Enter') commit();
          }}
          disabled={disabled}
          placeholder={t('datePlaceholder')}
          aria-label={ariaLabel || t('dateInputLabel')}
          aria-invalid={incomplete}
          className="h-full w-full min-w-0 flex-1 border-0 bg-transparent p-0 text-sm text-slate-900 outline-none placeholder:text-slate-400 disabled:cursor-not-allowed dark:text-slate-100 dark:placeholder:text-slate-500"
        />
        <button
          type="button"
          disabled={disabled}
          onClick={openPicker}
          aria-label={t('openCalendar')}
          className="flex h-8 w-8 flex-none items-center justify-center rounded-lg bg-slate-100 text-slate-600 focus:outline-none focus:ring-2 focus:ring-blue-500/40 disabled:cursor-not-allowed dark:bg-slate-800 dark:text-slate-300"
        >
          <CalendarDays aria-hidden="true" className="h-[18px] w-[18px]" />
        </button>
      </span>
    </span>
  );
};

export default LocalizedDateInput;
