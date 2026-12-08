(() => {
  const form = document.getElementById('claim-form');
  if (!form) return;
  const selector = 'input:not([type=hidden]):not([type=checkbox]):is(:disabled,[readonly]), select:disabled, textarea:is(:disabled,[readonly])';
  const tip = document.createElement('div');
  tip.className = 'locked-field-tooltip';
  tip.setAttribute('role', 'tooltip');
  tip.hidden = true;
  document.body.append(tip);
  let visibleFor = null;

  function hide() {
    visibleFor = null;
    tip.hidden = true;
  }

  function show(field) {
    const value = field instanceof HTMLSelectElement ? field.selectedOptions[0]?.textContent : field.value;
    if (!value?.trim()) {
      hide();
      return;
    }
    if (visibleFor === field && tip.textContent === value) return;
    visibleFor = field;
    tip.textContent = value;
    tip.hidden = false;
    const rect = field.getBoundingClientRect();
    const left = Math.max(8, Math.min(rect.left, window.innerWidth - tip.offsetWidth - 8));
    const below = rect.bottom + 7;
    const top = below + tip.offsetHeight > window.innerHeight - 8 ? rect.top - tip.offsetHeight - 7 : below;
    tip.style.left = `${left}px`;
    tip.style.top = `${Math.max(8, top)}px`;
  }

  form.addEventListener('pointermove', event => {
    if (event.pointerType === 'touch') return;
    const field = event.target.closest('.field')?.querySelector(selector);
    if (field) {
      const rect = field.getBoundingClientRect();
      if (event.clientX >= rect.left && event.clientX <= rect.right &&
          event.clientY >= rect.top && event.clientY <= rect.bottom) {
        show(field);
        return;
      }
    }
    hide();
  });
  form.addEventListener('pointerleave', hide);
  form.addEventListener('focusin', event => {
    if (event.target.matches(selector)) show(event.target);
  });
  form.addEventListener('focusout', hide);
  form.addEventListener('keydown', event => { if (event.key === 'Escape') hide(); });
  window.addEventListener('scroll', hide, true);
  window.addEventListener('resize', hide);
})();
