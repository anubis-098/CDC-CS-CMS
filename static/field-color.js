(() => {
  const dialog = document.getElementById('field-color-dialog');
  const toggle = document.getElementById('field-color-toggle');
  if (!dialog || !toggle) return;

  const DEFAULT_COLOR = '#fff4c7';
  const root = document.documentElement;
  const form = dialog.querySelector('form');
  const channels = [...dialog.querySelectorAll('[data-channel]')];
  const picker = dialog.querySelector('[type=color]');
  const code = dialog.querySelector('output');
  const nameInput = dialog.querySelector('.field-color-save input');
  const list = dialog.querySelector('.field-color-presets');
  const empty = dialog.querySelector('.field-color-empty');
  const status = dialog.querySelector('.field-color-status');
  let presets = JSON.parse(document.getElementById('field-color-presets-data').textContent) || [];
  let saved = root.style.getPropertyValue('--required-background').trim();
  let current = saved || DEFAULT_COLOR;
  let busy = false;

  const toRgb = color => [1, 3, 5].map(start => parseInt(color.slice(start, start + 2), 16));
  const toHex = rgb => `#${rgb.map(value => value.toString(16).padStart(2, '0')).join('')}`;

  // Keep in step with color_tone() in claims/preferences.py.
  function tone(color) {
    const [red, green, blue] = toRgb(color).map(value => {
      const channel = value / 255;
      return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue > 0.179 ? 'light' : 'dark';
  }

  function paint(color) {
    if (color) {
      root.style.setProperty('--required-background', color);
      root.dataset.requiredTone = tone(color);
    } else {
      root.style.removeProperty('--required-background');
      delete root.dataset.requiredTone;
    }
  }

  function select(color, source) {
    current = color;
    const rgb = toRgb(color);
    channels.forEach(input => { if (input !== source) input.value = rgb[input.dataset.channel]; });
    picker.value = color;
    code.textContent = `RGB(${rgb.join(', ')}) ${color.toUpperCase()}`;
    paint(color);
  }

  function renderPresets() {
    list.replaceChildren(...presets.map(preset => {
      const item = document.createElement('li');
      const use = document.createElement('button');
      const swatch = document.createElement('i');
      const label = document.createElement('span');
      const remove = document.createElement('button');
      use.type = remove.type = 'button';
      swatch.style.background = preset.color;
      label.textContent = preset.name;
      label.translate = false;
      use.append(swatch, label);
      use.addEventListener('click', () => select(preset.color));
      remove.textContent = '×';
      remove.setAttribute('aria-label', `ลบพรีเซ็ต ${preset.name}`);
      remove.addEventListener('click', async () => {
        if (await send({ action: 'delete_preset', name: preset.name })) {
          status.textContent = 'ลบพรีเซ็ตแล้ว';
          nameInput.focus();
        }
      });
      item.append(use, remove);
      return item;
    }));
    empty.hidden = presets.length > 0;
  }

  async function send(payload) {
    if (busy) return false;
    busy = true;
    status.textContent = '';
    try {
      const response = await fetch(dialog.dataset.url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json', Accept: 'application/json',
          'X-CSRFToken': form.elements.csrfmiddlewaretoken.value,
        },
        body: JSON.stringify(payload),
      });
      // An expired session redirects to the HTML sign-in page, which fails to parse here.
      const result = await response.json();
      if (!response.ok) {
        status.textContent = result.error;
        return false;
      }
      saved = result.color;
      presets = result.presets;
      renderPresets();
      return true;
    } catch {
      status.textContent = 'บันทึกไม่สำเร็จ กรุณาลองใหม่หรือเข้าสู่ระบบอีกครั้ง';
      return false;
    } finally {
      busy = false;
    }
  }

  async function savePreset() {
    const name = nameInput.value.trim();
    if (!name) {
      status.textContent = 'กรอกชื่อพรีเซ็ต 1-30 ตัวอักษร';
      nameInput.focus();
      return;
    }
    if (await send({ action: 'save_preset', name, color: current })) {
      nameInput.value = '';
      status.textContent = 'บันทึกพรีเซ็ตแล้ว';
    }
  }

  toggle.addEventListener('click', () => {
    status.textContent = '';
    select(saved || DEFAULT_COLOR);
    dialog.showModal();
  });
  channels.forEach(input => {
    input.addEventListener('input', () => {
      const rgb = toRgb(current);
      rgb[input.dataset.channel] = Math.min(255, Math.max(0, Math.round(Number(input.value) || 0)));
      select(toHex(rgb), input);
    });
    input.addEventListener('change', () => select(current));
  });
  picker.addEventListener('input', () => select(picker.value));
  nameInput.addEventListener('keydown', event => {
    if (event.key !== 'Enter' || event.isComposing) return;
    event.preventDefault();
    savePreset();
  });
  dialog.querySelector('[data-action=save_preset]').addEventListener('click', savePreset);
  dialog.querySelector('[data-action=cancel]').addEventListener('click', () => dialog.close());
  dialog.querySelector('[data-action=reset]').addEventListener('click', async () => {
    if (await send({ action: 'reset' })) dialog.close();
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (await send({ action: 'apply', color: current })) dialog.close();
  });
  // Close and Esc drop the live preview and return to the saved color.
  dialog.addEventListener('close', () => paint(saved));
  renderPresets();
})();
