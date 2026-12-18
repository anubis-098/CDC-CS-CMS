(() => {
  const form = document.getElementById('claim-form');
  const input = document.getElementById('id_document_number');
  const button = document.getElementById('load-document');
  const dialog = document.getElementById('document-number-dialog');
  if (!form || !input || !dialog) return;

  const status = document.getElementById('document-lookup-status');
  const existingLink = document.getElementById('open-existing-document');
  const editing = Boolean(form.dataset.claimId);
  const csrf = form.elements.csrfmiddlewaretoken.value;
  const auto = form.elements.auto_number;
  const PREFIX = /^CLM-[0-9]{6}-[DF]$/;
  let lastAuto = auto?.value === '1' ? input.value : '';
  let reserved = '', checked = '', state = '', pending = null, timer, submitting = false;

  function show(kind, url) {
    document.getElementById('document-number-title').textContent =
      kind === 'busy' ? 'เลขเอกสารกำลังถูกใช้งาน' : 'พบเลขเอกสารเดิม';
    document.getElementById('document-number-message').textContent = kind === 'busy'
      ? 'อีกเครื่องหรืออีกเซสชันกำลังกรอกเอกสารเลขนี้ กรุณารอให้ปิดฟอร์มหรือเลือกเลขอื่น'
      : 'เลขนี้มีเอกสารบันทึกไว้แล้ว หากเปิดเอกสารเดิม ข้อมูลที่ยังไม่ได้บันทึกในฟอร์มนี้จะหายไป';
    existingLink.hidden = !url;
    if (url) existingLink.href = url;
    else existingLink.removeAttribute('href');
    if (!dialog.open) dialog.showModal();
  }

  function request(number, action = 'check') {
    return fetch(form.dataset.documentReservationUrl, {
      method: 'POST',
      headers: { 'X-CSRFToken': csrf, Accept: 'application/json' },
      body: new URLSearchParams({ number, action, claim: form.dataset.claimId }),
      keepalive: action === 'release',
    });
  }

  function release(number) {
    if (number) request(number, 'release').catch(() => {});
  }

  // The server assigns automatic numbers while saving, so there is nothing to reserve.
  function needsServerCheck(number) {
    return Boolean(number) && (editing || (auto.value !== '1' && !PREFIX.test(number)));
  }

  function check(showAgain = false) {
    const number = input.value.trim();
    if (pending?.number === number) return pending.promise;
    if (!needsServerCheck(number)) {
      checked = number;
      state = 'available';
      return Promise.resolve(state);
    }
    const current = { number };
    current.promise = (async () => {
      try {
        const response = await request(number);
        const result = await response.json();
        if (input.value.trim() !== number) {
          if (result.state === 'reserved') release(number);
          return '';
        }
        const changed = checked !== number || state !== result.state;
        checked = number;
        state = result.state;
        if (state === 'reserved') reserved = number;
        if ((state === 'busy' || state === 'exists') && (changed || showAgain)) show(state, result.url);
        if (!editing && state === 'reserved') status.textContent = 'จองเลขเอกสารสำหรับฟอร์มนี้แล้ว';
        return state;
      } catch {
        if (input.value.trim() === number) status.textContent = 'ตรวจสอบเลขเอกสารไม่ได้ กรุณาลองอีกครั้ง';
        return '';
      } finally {
        if (pending === current) pending = null;
      }
    })();
    pending = current;
    return current.promise;
  }

  // Show the next running number for a bare prefix such as CLM-202612-F.
  async function fillNext() {
    const prefix = input.value.trim();
    try {
      const response = await request(prefix, 'next');
      if (!response.ok) return;
      const { number } = await response.json();
      if (input.value.trim() !== prefix) return;
      input.value = lastAuto = number;
      auto.value = '1';
      input.dispatchEvent(new Event('document:auto', { bubbles: true }));
    } catch {
      // The server still assigns the number when the form is saved.
    }
  }

  // Run when the user finishes editing the number.
  function settle(showAgain) {
    if (!editing) {
      const number = input.value.trim();
      if (!number || PREFIX.test(number)) return fillNext();
      input.value = number.replace(/^(CLM-[0-9]{6}-[DF])([0-9]{1,2})$/, (_, prefix, serial) => prefix + serial.padStart(3, '0'));
    }
    return check(showAgain);
  }

  if (dialog.dataset.busy) show('busy');
  input.addEventListener('input', () => {
    clearTimeout(timer);
    if (reserved && reserved !== input.value.trim()) {
      release(reserved);
      reserved = '';
    }
    if (auto) {
      const value = input.value.trim();
      const swapped = lastAuto.replace(/-([DF])(?=[0-9]+$)/, (_, letter) => letter === 'D' ? '-F' : '-D');
      auto.value = value && value === lastAuto ? '1' : '';
      // Changing only D/F keeps automatic numbering and moves to the other series.
      if (lastAuto && value === swapped) {
        input.value = value.replace(/[0-9]+$/, '');
        fillNext();
        return;
      }
    }
    timer = setTimeout(() => check(), 400);
  });
  input.addEventListener('change', () => settle());
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter' && !editing) {
      event.preventDefault();
      settle(true);
    }
  });
  button?.addEventListener('click', () => settle(true));
  form.addEventListener('submit', async event => {
    if (submitting) return;
    const number = input.value.trim();
    // Nothing to confirm with the server: let this submit go ahead.
    if (!needsServerCheck(number)) return;
    event.preventDefault();
    const submitter = event.submitter ?? undefined;
    const result = await check(true);
    if (input.value.trim() !== number || !['available', 'reserved'].includes(result)) return;
    // Browsers ignore requestSubmit() while the first submit event is still being dispatched.
    setTimeout(() => {
      submitting = true;
      try {
        form.requestSubmit(submitter);
      } finally {
        submitting = false;
      }
    });
  });
  let leavingForSave = false;
  form.addEventListener('submit', event => { if (!event.defaultPrevented) leavingForSave = true; });
  window.addEventListener('pagehide', () => { if (!leavingForSave) release(reserved); });
  window.addEventListener('pageshow', () => { leavingForSave = false; check(); });
  setInterval(() => { if (editing || reserved || state === 'busy') check(); }, 10000);
  if (!editing && PREFIX.test(input.value.trim())) fillNext();
  else check();
})();
