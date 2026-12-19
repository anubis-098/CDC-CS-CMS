(() => {
  const dialog = document.getElementById('master-upload-dialog');
  if (!dialog) return;

  const title = document.getElementById('master-upload-title');
  const status = document.getElementById('master-upload-status');
  const progress = document.getElementById('master-upload-progress');
  const percent = document.getElementById('master-upload-percent');
  const close = document.getElementById('master-upload-close');
  let uploading = false;

  function setProgress(value) {
    progress.value = value;
    percent.textContent = `${value}%`;
  }

  document.querySelectorAll('form[data-confirm]').forEach(form => {
    form.addEventListener('submit', event => {
      const message = form.dataset.confirm;
      if (!confirm(window.cdcTranslate?.(message) ?? message)) event.preventDefault();
    });
  });

  dialog.addEventListener('cancel', event => {
    if (uploading) event.preventDefault();
  });

  document.querySelectorAll('[data-master-upload]').forEach(form => {
    form.addEventListener('submit', event => {
      event.preventDefault();
      if (uploading) return;
      const file = form.querySelector('input[type="file"]').files[0];
      if (!file) return;

      const request = new XMLHttpRequest();
      const submit = event.submitter || form.querySelector('button[type="submit"]');
      const hex = Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('');
      const uploadId = [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
      const progressUrl = dialog.dataset.progressUrl.replace('00000000-0000-0000-0000-000000000000', uploadId);
      let processing = false;
      uploading = true;
      submit.disabled = true;
      title.textContent = 'กำลังอัปโหลด';
      status.textContent = file.name;
      close.hidden = true;
      setProgress(0);
      dialog.showModal();

      function succeed(url) {
        processing = false;
        setProgress(100);
        title.textContent = 'อัปโหลดสำเร็จ';
        status.textContent = 'บันทึกข้อมูลเรียบร้อย';
        setTimeout(() => window.location.assign(url), 400);
      }

      function fail(message) {
        processing = false;
        uploading = false;
        submit.disabled = false;
        title.textContent = 'อัปโหลดไม่สำเร็จ';
        status.textContent = message;
        close.hidden = false;
        close.focus();
      }

      async function pollProgress() {
        try {
          const response = await fetch(progressUrl, { cache: 'no-store' });
          if (response.ok && processing) {
            const update = await response.json();
            // The server imports in the background and reports the outcome here.
            if (processing && update.state === 'done') {
              succeed(update.url);
              return;
            }
            if (processing && update.state === 'error') {
              fail(update.message);
              return;
            }
            if (processing && Number.isInteger(update.percent)) {
              setProgress(update.percent);
              status.textContent = update.message;
            }
          }
        } catch {
          // Keep polling: a brief network error should not stop tracking the import.
        }
        if (processing) setTimeout(pollProgress, 750);
      }

      request.upload.addEventListener('progress', event => {
        if (event.lengthComputable) setProgress(Math.min(99, Math.floor(event.loaded / event.total * 100)));
      });
      request.upload.addEventListener('load', () => {
        processing = true;
        setProgress(0);
        title.textContent = 'กำลังนำเข้าข้อมูล';
        status.textContent = 'ส่งไฟล์ครบแล้ว กำลังตรวจสอบไฟล์';
        pollProgress();
      });
      request.addEventListener('load', () => {
        if (request.status === 202) {
          // Accepted: keep polling until the background import finishes.
          if (!processing) {
            processing = true;
            pollProgress();
          }
          return;
        }
        if (request.status >= 200 && request.status < 300 && request.response?.url) {
          succeed(request.response.url);
          return;
        }
        fail(request.response?.error || 'ระบบไม่ได้ยืนยันผลการนำเข้า กรุณาตรวจข้อมูลล่าสุดก่อนลองอีกครั้ง');
      });
      request.addEventListener('error', () => fail('การเชื่อมต่อขัดข้อง กรุณาตรวจข้อมูลล่าสุดก่อนลองอีกครั้ง'));
      request.open('POST', form.action);
      request.responseType = 'json';
      request.setRequestHeader('Accept', 'application/json');
      const data = new FormData(form);
      data.set('progress_id', uploadId);
      request.send(data);
    });
  });
})();
