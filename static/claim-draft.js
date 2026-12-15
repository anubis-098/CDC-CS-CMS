// Keeps an unsaved new claim in this browser tab so a refresh does not lose it.
(() => {
  const form = document.getElementById('claim-form');
  if (!form) return;
  const key = form.dataset.draftKey;
  const submittedKey = `${key}-submitted`;
  let storage;
  try { storage = window.sessionStorage; storage.getItem(key); } catch { return; }

  if (form.dataset.claimId) {
    // Saving a new claim redirects here, so its draft is finished.
    if (storage.getItem(submittedKey)) {
      storage.removeItem(key);
      storage.removeItem(submittedKey);
    }
    return;
  }
  storage.removeItem(submittedKey);

  const number = form.elements.document_number;
  const auto = form.elements.auto_number;
  const total = form.elements['items-TOTAL_FORMS'];
  const rows = document.getElementById('items-body');
  const notice = document.getElementById('draft-notice');
  const bound = form.hasAttribute('data-draft-bound');
  // Browsers may restore this hidden counter on refresh although the added rows are gone.
  total.value = rows.querySelectorAll('.item-row').length;
  const emptyRows = total.value;
  let timer, submitted = false, discarded = false;

  const fields = () => [...form.elements].filter(field => field.name && field !== number
    && !field.disabled && field.matches('input:not([type=hidden]), select, textarea'));

  function initialValue(field) {
    if (field.type === 'checkbox') return field.defaultChecked;
    if (field.tagName !== 'SELECT') return field.defaultValue;
    return ([...field.options].find(option => option.defaultSelected) ?? field.options[0])?.value ?? '';
  }

  function save() {
    clearTimeout(timer);
    if (discarded) return;
    const values = fields().map(field => [field, field.type === 'checkbox' ? field.checked : field.value]);
    const unchanged = !bound && auto.value === '1' && number.value === number.defaultValue
      && total.value === emptyRows && values.every(([field, value]) => value === initialValue(field));
    try {
      if (unchanged) storage.removeItem(key);
      else {
        storage.setItem(key, JSON.stringify({
          number: number.value, auto: auto.value === '1', rows: Number(total.value),
          values: Object.fromEntries(values.map(([field, value]) => [field.name, value])),
        }));
      }
    } catch {
      // Storage is full or blocked; the form itself still works.
    }
  }

  function restore(draft) {
    while (Number(total.value) < draft.rows) appendItemRow();
    for (const field of fields()) {
      if (!Object.hasOwn(draft.values, field.name)) continue;
      const value = draft.values[field.name];
      if (field.type === 'checkbox') field.checked = value;
      else if (field.tagName !== 'SELECT' || [...field.options].some(option => option.value === value)) field.value = value;
    }
    if (!draft.auto) {
      number.value = draft.number;
      auto.value = '';
    } else {
      // Someone may have used the old number; document-lookup.js asks for the next one in this series.
      const letter = draft.number.match(/-([DF])[0-9]*$/)?.[1] ?? 'D';
      if (!number.defaultValue.includes(`-${letter}`)) number.value = number.defaultValue.replace(/-[DF][0-9]*$/, `-${letter}`);
      else number.value = number.defaultValue;
    }
    rows.querySelectorAll('.item-row').forEach(updateRow);
    updateAddItem();
    form.setAttribute('data-draft-restored', '');
    notice.hidden = false;
  }

  if (!bound) {
    try {
      const draft = JSON.parse(storage.getItem(key));
      if (draft) restore(draft);
    } catch {
      storage.removeItem(key);
    }
  }

  const schedule = () => { clearTimeout(timer); timer = setTimeout(save, 300); };
  ['input', 'change', 'document:auto'].forEach(type => form.addEventListener(type, schedule));
  document.getElementById('add-item')?.addEventListener('click', schedule);
  // Report lookups fill fields without events, so also save when leaving the page.
  window.addEventListener('pagehide', save);
  // Listen on window so document-lookup.js can block the submit first.
  window.addEventListener('submit', event => {
    if (event.target !== form || event.defaultPrevented) return;
    submitted = true;
    storage.setItem(submittedKey, '1');
  });
  window.addEventListener('pageshow', event => {
    // Returning with Back after a successful save must not bring the saved claim back as a draft.
    if (event.persisted && submitted && !storage.getItem(key)) {
      discarded = true;
      window.location.reload();
    }
  });
  document.getElementById('discard-draft').addEventListener('click', () => {
    discarded = true;
    storage.removeItem(key);
    window.location.assign(window.location.pathname);
  });
})();
