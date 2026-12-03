(() => {
  'use strict';

  function formatPhone(raw, previousDigits = '') {
    const text = String(raw || '').trim();
    let digits = text.replace(/\D/g, '');
    const bulkWithCountryCode = digits.length >= 12 && digits.length <= 13 && digits.length - previousDigits.length > 1;
    if ((text.startsWith('+55') || bulkWithCountryCode) && digits.startsWith('55')) {
      digits = digits.slice(2);
    }
    digits = digits.slice(0, 11);
    if (!digits.length) return '';
    if (digits.length <= 2) return `(${digits}`;
    if (digits.length <= 6) return `(${digits.slice(0, 2)}) ${digits.slice(2)}`;
    if (digits.length <= 10) return `(${digits.slice(0, 2)}) ${digits.slice(2, 6)}-${digits.slice(6)}`;
    return `(${digits.slice(0, 2)}) ${digits.slice(2, 7)}-${digits.slice(7)}`;
  }

  function cursorPositionForDigitCount(formatted, count) {
    if (count <= 0) return 0;
    let seen = 0;
    for (let i = 0; i < formatted.length; i++) {
      if (/\d/.test(formatted[i])) {
        seen++;
        if (seen === count) return i + 1;
      }
    }
    return formatted.length;
  }

  document.querySelectorAll('input[name="phone"]').forEach((input) => {
    let previousDigits = input.value.replace(/\D/g, '');
    if (input.value) {
      input.value = formatPhone(input.value, '');
      previousDigits = input.value.replace(/\D/g, '');
    }

    input.addEventListener('input', () => {
      const start = input.selectionStart ?? input.value.length;
      const digitsBeforeCursor = input.value.slice(0, start).replace(/\D/g, '').length;
      const formatted = formatPhone(input.value, previousDigits);
      if (input.value !== formatted) {
        input.value = formatted;
        if (document.activeElement === input && typeof input.setSelectionRange === 'function') {
          const pos = cursorPositionForDigitCount(formatted, digitsBeforeCursor);
          input.setSelectionRange(pos, pos);
        }
      }
      previousDigits = formatted.replace(/\D/g, '');
    });
  });
})();
