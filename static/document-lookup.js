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

  function check(showAgain = false) {
    const number = input.value.trim();
    if (pending?.number === number) return pending.promise;
    if (!number || (!editing && /^CLM-[0-9]{6}-[DF]$/.test(number))) {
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

  if (dialog.dataset.busy) show('busy');
  input.addEventListener('input', () => {
    clearTimeout(timer);
    if (reserved && reserved !== input.value.trim()) {
      release(reserved);
      reserved = '';
    }
    timer = setTimeout(() => check(), 400);
  });
  input.addEventListener('change', () => check());
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter' && !editing) {
      event.preventDefault();
      check(true);
    }
  });
  button?.addEventListener('click', () => check(true));
  form.addEventListener('submit', async event => {
    if (submitting) return;
    event.preventDefault();
    const number = input.value.trim();
    const result = await check(true);
    if (input.value.trim() !== number || !['available', 'reserved'].includes(result)) return;
    submitting = true;
    try {
      form.requestSubmit(event.submitter ?? undefined);
    } finally {
      submitting = false;
    }
  });
  let leavingForSave = false;
  form.addEventListener('submit', event => { if (!event.defaultPrevented) leavingForSave = true; });
  window.addEventListener('pagehide', () => { if (!leavingForSave) release(reserved); });
  window.addEventListener('pageshow', () => { leavingForSave = false; check(); });
  setInterval(() => { if (editing || reserved || state === 'busy') check(); }, 10000);
  check();
})();
