(() => {
  const form = document.getElementById('claim-export-form');
  if (!form) return;
  const boxes = [...document.querySelectorAll('input[name="id"][form="claim-export-form"]')];
  const all = document.querySelector('.select-all[form="claim-export-form"]');
  const count = form.querySelector('.selection-count');
  const button = form.querySelector('button[type="submit"]');
  // The select-all box must not travel with the export request.
  all?.removeAttribute('name');

  function update() {
    const chosen = boxes.filter(box => box.checked).length;
    count.textContent = chosen ? `เลือก ${chosen} รายการ` : 'ยังไม่ได้เลือกเอกสาร';
    button.disabled = !chosen;
    if (all) {
      all.checked = chosen > 0 && chosen === boxes.length;
      all.indeterminate = chosen > 0 && chosen < boxes.length;
      all.disabled = !boxes.length;
    }
  }

  all?.addEventListener('change', () => {
    boxes.forEach(box => { box.checked = all.checked; });
    update();
  });
  boxes.forEach(box => box.addEventListener('change', update));
  // Browsers may restore ticks when returning with Back.
  window.addEventListener('pageshow', update);
  update();
})();
