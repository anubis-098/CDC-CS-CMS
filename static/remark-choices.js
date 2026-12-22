// Some reasons come with a fixed list of remarks: show the remark as a dropdown for them.
(() => {
  const form = document.getElementById('claim-form');
  if (!form) return;
  const PLACEHOLDER = '— เลือกหมายเหตุ —';
  const textInputs = new WeakMap();

  function choicesFor(reason) {
    try {
      return JSON.parse(reason.dataset.remarkChoices || '{}')[reason.value] || null;
    } catch {
      return null;
    }
  }

  function replace(current, next) {
    for (const name of ['name', 'id', 'className']) next[name] = current[name];
    for (const attribute of ['aria-describedby', 'aria-invalid']) {
      if (current.hasAttribute(attribute)) next.setAttribute(attribute, current.getAttribute(attribute));
    }
    current.replaceWith(next);
  }

  function sync(reason) {
    const card = reason.closest('.item-card');
    const current = card?.querySelector('[name$="-remark"]');
    if (!current) return;
    const choices = choicesFor(reason);
    current.closest('.field')?.classList.toggle('field-required', Boolean(choices));
    if (choices) {
      if (current.tagName === 'SELECT' && current.dataset.reason === reason.value) return;
      const input = textInputs.get(current) || current;
      const select = document.createElement('select');
      select.dataset.reason = reason.value;
      select.add(new Option(window.cdcTranslate?.(PLACEHOLDER) ?? PLACEHOLDER, ''));
      choices.forEach(choice => select.add(new Option(choice, choice)));
      // Keep a remark saved before the list existed instead of silently dropping it.
      if (input.value && !choices.includes(input.value) && input.value === input.defaultValue) {
        select.add(new Option(input.value, input.value));
      }
      select.value = [...select.options].some(option => option.value === input.value) ? input.value : '';
      // The column is narrow, so show the whole remark on hover.
      const showTitle = () => { select.title = select.value; };
      select.addEventListener('change', showTitle);
      showTitle();
      textInputs.set(select, input);
      replace(current, select);
      select.dispatchEvent(new Event('change', { bubbles: true }));
    } else if (current.tagName === 'SELECT') {
      const input = textInputs.get(current);
      if (!input) return;
      replace(current, input);
      input.dispatchEvent(new Event('change', { bubbles: true }));
    }
  }

  form.addEventListener('change', event => {
    if (event.target.matches('[name$="-reason"]')) sync(event.target);
  });
  form.querySelectorAll('[name$="-reason"]').forEach(sync);
})();
