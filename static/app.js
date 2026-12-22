document.getElementById('print')?.addEventListener('click', () => window.print());
// Forms with data-confirm ask before they are sent, e.g. deleting a claim or clearing a report.
document.addEventListener('submit', event => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement) || !form.dataset.confirm) return;
  const message = form.dataset.confirm;
  if (!confirm(window.cdcTranslate?.(message) ?? message)) event.preventDefault();
});
const claimForm = document.getElementById('claim-form');
if (claimForm) {
  let dirty = false;
  function markDirty(event) {
    if (event.target.id !== 'item-scroll-range') dirty = true;
  }
  claimForm.addEventListener('input', markDirty);
  claimForm.addEventListener('change', markDirty);
  document.querySelectorAll('.print-saved-document').forEach(link => {
    link.addEventListener('click', event => {
      const message = 'มีข้อมูลที่ยังไม่ได้บันทึก ต้องการออกจากหน้านี้เพื่อพิมพ์เอกสารที่บันทึกไว้หรือไม่?';
      if (dirty && !confirm(window.cdcTranslate?.(message) ?? message)) event.preventDefault();
    });
  });
}
const undoClear = document.getElementById('undo-clear');
const clearStatus = document.getElementById('clear-form-status');
let beforeClear = null;
document.getElementById('clear-form')?.addEventListener('click', () => {
  if (!claimForm) return;
  const fields = [...claimForm.querySelectorAll('input, textarea, select')].filter(field =>
    !field.disabled && !field.readOnly && field.name !== 'document_number'
    && !['hidden', 'checkbox', 'radio', 'submit', 'button', 'range'].includes(field.type));
  // Keep primary keys, formset counts, CSRF, document identity and deletion flags.
  beforeClear = fields.map(field => ({ field, value: field.value }));
  fields.forEach(field => {
    if (field.tagName === 'SELECT' && ![...field.options].some(option => option.value === '')) {
      const blank = new Option('— เลือก —', '');
      blank.dataset.clearPlaceholder = 'true';
      field.prepend(blank);
    }
    field.value = '';
    field.dispatchEvent(new Event('input', { bubbles: true }));
    field.dispatchEvent(new Event('change', { bubbles: true }));
  });
  undoClear.hidden = false;
  clearStatus.textContent = 'ล้างค่าในฟอร์มแล้ว ยังไม่ได้บันทึกลงฐานข้อมูล';
  fields[0]?.focus({ preventScroll: true });
});
undoClear?.addEventListener('click', () => {
  beforeClear?.forEach(({ field, value }) => {
    field.querySelectorAll('option[data-clear-placeholder]').forEach(option => option.remove());
    field.value = value;
    field.dispatchEvent(new Event('change', { bubbles: true }));
  });
  body?.querySelectorAll('.item-row').forEach(updateRow);
  beforeClear = null;
  undoClear.hidden = true;
  clearStatus.textContent = 'คืนค่าก่อนล้างแล้ว';
});
const body = document.getElementById('items-body');
function updateRow(row) {
  const shipped = row.querySelector('[name$="-wmos_shipped_mu"]');
  const claim = row.querySelector('[name$="-st_claim"]');
  const deleted = row.querySelector('[name$="-DELETE"]');
  row.classList.toggle('deleted', Boolean(deleted?.checked));
  const output = row.querySelector('.diff');
  const complete = shipped.value !== '' && claim.value !== '' && Number.isFinite(Number(shipped.value)) && Number.isFinite(Number(claim.value));
  const difference = complete ? Math.round(Number(shipped.value) * 1000) - Math.round(Number(claim.value) * 1000) : null;
  output.textContent = complete ? (difference / 1000).toFixed(3) : '—';
  output.classList.toggle('diff-match', complete && difference === 0);
  output.classList.toggle('diff-mismatch', complete && difference !== 0);
}
const addItem = document.getElementById('add-item');
const maxItems = Number(document.getElementById('id_items-MAX_NUM_FORMS')?.value);

function updateAddItem() {
  if (addItem) addItem.disabled = body.querySelectorAll('.item-row:not(.deleted)').length >= maxItems;
}

body?.addEventListener('input', event => {
  const row = event.target.closest('.item-row');
  const deletion = event.target.matches('[name$="-DELETE"]');
  if (deletion && !event.target.checked && row?.classList.contains('deleted') && addItem?.disabled) {
    event.target.checked = true;
  }
  if (row) updateRow(row);
  if (deletion) updateAddItem();
});
body?.querySelectorAll('.item-row').forEach(updateRow);
body?.addEventListener('wmos:quantity', event => updateRow(event.target));
updateAddItem();
// Also used by claim-draft.js to rebuild the rows of a restored draft.
function appendItemRow() {
  const total = document.getElementById('id_items-TOTAL_FORMS');
  body.insertAdjacentHTML('beforeend', document.getElementById('empty-item').innerHTML.replaceAll('__prefix__', total.value));
  total.value = Number(total.value) + 1;
  return body.lastElementChild;
}
addItem?.addEventListener('click', () => {
  const previous = [...body.querySelectorAll('.item-row:not(.deleted)')].at(-1);
  const row = appendItemRow();
  const shipment = row.querySelector('[name$="-shipment_no"]');
  const po = row.querySelector('[name$="-po_no"]');
  if (previous) {
    shipment.value = previous.querySelector('[name$="-shipment_no"]').value;
    po.value = previous.querySelector('[name$="-po_no"]').value;
  }
  updateRow(row);
  updateAddItem();
  const branch = claimForm.elements.branch;
  if (!branch.value.trim()) branch.focus();
  else if (!shipment.value) shipment.focus();
  else if (!po.value) po.focus();
  else row.querySelector('[name$="-item_code"]').focus();
});

const itemScroll = document.getElementById('item-scroll');
const itemScrollbar = document.getElementById('item-scrollbar');
const itemScrollRange = document.getElementById('item-scroll-range');
if (itemScroll && itemScrollbar && itemScrollRange) {
  function syncItemSlider() {
    const maximum = itemScroll.scrollWidth - itemScroll.clientWidth;
    itemScrollbar.hidden = maximum < 1;
    itemScroll.classList.toggle('has-slider', maximum >= 1);
    const visibleShare = itemScroll.clientWidth / Math.max(1, itemScroll.scrollWidth);
    itemScrollRange.style.setProperty('--item-scroll-thumb-width', `${visibleShare * 100}%`);
    itemScrollRange.max = String(Math.max(1, maximum));
    itemScrollRange.value = String(Math.round(itemScroll.scrollLeft));
  }

  itemScrollRange.addEventListener('input', () => { itemScroll.scrollLeft = Number(itemScrollRange.value); });
  itemScroll.addEventListener('scroll', syncItemSlider, { passive: true });
  const itemScrollObserver = new ResizeObserver(syncItemSlider);
  itemScrollObserver.observe(itemScroll);
  itemScrollObserver.observe(body);
  syncItemSlider();
}
