(() => {
  const form = document.getElementById('claim-form');
  const url = form?.dataset.wmosUrl;
  if (!url) return;

  const branch = form.elements.branch;
  const branchName = form.elements.branch_name;
  const keys = { item: 'item_code', po: 'po_no', shipment: 'shipment_no' };
  // Read-only fields filled from the report.
  const reportFields = ['lot', 'seal_number', 'sup_code'];
  const requests = new WeakMap();
  const priorValue = new WeakMap();
  const field = (row, name) => row.querySelector(`[name$="-${name}"]`);
  const infoDialog = document.getElementById('wmos-info-dialog');

  function setShippedQuantity(row, quantity) {
    field(row, 'wmos_shipped_mu').value = quantity ?? '';
    row.dispatchEvent(new Event('wmos:quantity', { bubbles: true }));
  }

  function updateDetails(list, data) {
    list.replaceChildren();
    for (const [label, values] of Object.entries(data)) {
      const group = document.createElement('div');
      const title = document.createElement('dt');
      title.textContent = label;
      const description = document.createElement('dd');
      description.textContent = values.join(', ');
      group.append(title, description);
      list.append(group);
    }
  }

  form.addEventListener('click', event => {
    const button = event.target.closest('.wmos-info');
    if (!button || !infoDialog) return;
    const list = button.closest('.item-row').querySelector('.wmos-details');
    infoDialog.querySelector('.wmos-info-content')
      .replaceChildren(...Array.from(list.children, child => child.cloneNode(true)));
    infoDialog.showModal();
  });

  async function search(row, quantitiesOnly = false) {
    const params = new URLSearchParams({ branch: branch.value.trim() });
    for (const [key, name] of Object.entries(keys)) params.set(key, field(row, name).value.trim());

    requests.get(row)?.abort();
    const status = row.querySelector('.wmos-status');
    const panel = row.querySelector('.wmos-details');
    const info = row.querySelector('.wmos-info');
    setShippedQuantity(row, null);
    if (!quantitiesOnly) {
      for (const name of reportFields) field(row, name).value = '';
      info.hidden = true;
      for (const name of ['item_name', 'supplier']) field(row, name).readOnly = false;
    }
    if (!params.get('item') || (!params.get('branch') && !params.get('shipment'))) {
      status.textContent = '';
      return;
    }
    const controller = new AbortController();
    requests.set(row, controller);
    status.textContent = 'กำลังค้นหา WMoS Report…';
    try {
      const response = await fetch(`${url}?${params}`, { signal: controller.signal });
      if (!response.ok) throw new Error('Lookup failed');
      const data = await response.json();
      if (controller.signal.aborted) return;
      if (data.values && !quantitiesOnly) {
        if (data.values.branch_name) branchName.value = data.values.branch_name;
        for (const name of reportFields) field(row, name).value = data.values[name] ?? '';
        for (const name of ['item_name', 'supplier']) {
          if (!data.values[name]) continue;
          const input = field(row, name);
          input.value = data.values[name];
          input.readOnly = true;
        }
      }
      const quantity = data.quantities?.wmos_shipped_mu;
      setShippedQuantity(row, quantity);
      const hasQuantities = quantity != null;
      if (quantitiesOnly || data.state === 'quantity_only') {
        status.textContent = hasQuantities ? '' : 'ไม่พบจำนวนจัดส่งใน Report ล่าสุด';
        return;
      }
      if (data.state !== 'matched') {
        status.textContent = data.state === 'ambiguous'
          ? 'พบหลายชุด กรุณาตรวจ Shipment ID และ POT No. หรือกรอกข้อมูลเอง'
          : 'ไม่พบรายการที่ตรงกันใน Report ล่าสุด';
        return;
      }
      updateDetails(panel, data.details);
      info.hidden = !panel.childElementCount;
      status.textContent = params.get('shipment') && !hasQuantities
        ? 'Report ชุดนี้ยังไม่มี Shipped QTY กรุณาอัปโหลด Report ใหม่' : '';
    } catch (error) {
      if (error.name !== 'AbortError') status.textContent = 'ค้นหา Report ไม่สำเร็จ กรุณาลองอีกครั้ง';
    }
  }

  form.addEventListener('focusin', event => {
    priorValue.set(event.target, event.target.value);
  });

  form.addEventListener('change', event => {
    const input = event.target;
    if (input === branch) {
      form.querySelectorAll('.item-row:not(.deleted)').forEach(row => search(row));
      return;
    }
    const row = input.closest('.item-row');
    if (!row || !Object.values(keys).some(name => field(row, name) === input)) return;
    const previous = priorValue.get(input);
    priorValue.set(input, input.value);
    const source = input === field(row, 'shipment_no') || input === field(row, 'po_no');
    // Filling in a blank optional field keeps what was already typed; changing one starts over.
    if (source && previous?.trim() && previous.trim() !== input.value.trim()) {
      const downstream = ['item_code', 'item_name', 'supplier'];
      if (input === field(row, 'shipment_no')) downstream.push('po_no');
      downstream.forEach(name => { field(row, name).value = ''; });
    }
    search(row);
  });
  form.querySelectorAll('.item-row:not(.deleted)').forEach(row => {
    // A restored draft holds only typed values, so reload everything that came from the report.
    if (form.hasAttribute('data-draft-restored')) search(row);
    else if (field(row, 'shipment_no')?.value && !row.hasAttribute('data-wmos-quantity-verified')) {
      search(row, true);
    }
  });
})();
