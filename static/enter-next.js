(() => {
  const form = document.getElementById('claim-form');
  if (!form) return;
  const SKIPPED_TYPES = ['hidden', 'checkbox', 'radio', 'submit', 'button', 'reset', 'range', 'file'];

  function fillable(element) {
    if (element.disabled || element.readOnly || element.tabIndex < 0) return false;
    if (element.tagName === 'INPUT' && SKIPPED_TYPES.includes(element.type)) return false;
    return element.getClientRects().length > 0;
  }

  // Enter moves to the next field like Tab instead of saving the form.
  form.addEventListener('keydown', event => {
    if (event.key !== 'Enter' || event.defaultPrevented || event.isComposing) return;
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    const field = event.target;
    if (!field.matches('input, select') || !fillable(field)) return;
    event.preventDefault();
    const fields = [...form.querySelectorAll('input, select, textarea')].filter(fillable);
    const next = fields[fields.indexOf(field) + (event.shiftKey ? -1 : 1)];
    if (next) {
      next.focus();
      // Select existing text so typing replaces it, as Tab does; some input types cannot select.
      if (next.tagName === 'INPUT' && next.value) try { next.select(); } catch { /* keep the caret */ }
    }
  });
})();
