(() => {
  const dialog = document.getElementById('field-color-dialog');
  const menu = document.getElementById('settings-menu');
  const gear = document.getElementById('settings-toggle');
  if (!dialog || !menu || !gear) return;

  const MAX_SLOTS = 20;
  const root = document.documentElement;
  const form = dialog.querySelector('form');
  const tray = dialog.querySelector('.color-tray');
  const hueInput = dialog.querySelector('.color-hue');
  const code = dialog.querySelector('.color-code');
  const slots = dialog.querySelector('.color-slots');
  const count = dialog.querySelector('.color-slots-count');
  const status = dialog.querySelector('.field-color-status');
  // Saved values change only after the server accepts them; color and presets are the dialog's draft.
  let savedPresets = JSON.parse(document.getElementById('field-color-presets-data').textContent) || [];
  let savedColor = root.style.getPropertyValue('--required-background').trim();
  let presets = [];
  let color = '';
  let hue = 48, saturation = 0, brightness = 1;
  let busy = false;

  /* Menu */
  gear.addEventListener('click', () => {
    const rect = gear.getBoundingClientRect();
    const above = rect.top > 160;
    menu.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - 258))}px`;
    menu.style.top = above ? 'auto' : `${rect.bottom + 8}px`;
    menu.style.bottom = above ? `${window.innerHeight - rect.top + 8}px` : 'auto';
  });
  menu.addEventListener('toggle', event => gear.setAttribute('aria-expanded', String(event.newState === 'open')));
  window.addEventListener('resize', () => menu.hidePopover());

  /* Color math */
  const clamp = value => Math.min(1, Math.max(0, value));
  const toRgb = hex => [1, 3, 5].map(start => parseInt(hex.slice(start, start + 2), 16));

  function hsvToHex() {
    const channel = offset => {
      const k = (offset + hue / 60) % 6;
      const value = brightness * (1 - saturation * Math.max(0, Math.min(k, 4 - k, 1)));
      return Math.round(value * 255).toString(16).padStart(2, '0');
    };
    return `#${channel(5)}${channel(3)}${channel(1)}`;
  }

  function readHsv(hex) {
    const [red, green, blue] = toRgb(hex).map(value => value / 255);
    const max = Math.max(red, green, blue);
    const range = max - Math.min(red, green, blue);
    // Grays have no hue, so keep the one already on the slider.
    if (range) {
      const sector = max === red ? (green - blue) / range
        : max === green ? 2 + (blue - red) / range : 4 + (red - green) / range;
      hue = (sector * 60 + 360) % 360;
    }
    saturation = max ? range / max : 0;
    brightness = max;
  }

  // Keep in step with color_tone() in claims/preferences.py.
  function tone(hex) {
    const [red, green, blue] = toRgb(hex).map(value => {
      const channel = value / 255;
      return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue > 0.179 ? 'light' : 'dark';
  }

  function paint(value) {
    if (value) {
      root.style.setProperty('--required-background', value);
      root.dataset.requiredTone = tone(value);
    } else {
      root.style.removeProperty('--required-background');
      delete root.dataset.requiredTone;
    }
  }

  /* Dialog */
  // A blank color means "use the default highlight of the current theme".
  const shownColor = () => color || (root.dataset.theme === 'dark' ? '#2e2717' : '#fff4c7');

  function showStatus(message = '') {
    const dirty = color !== savedColor || presets.join() !== savedPresets.join();
    status.textContent = message || (dirty ? 'ยังไม่ได้บันทึกการตั้งค่า' : '');
  }

  function refresh({ keepCode = false, message = '' } = {}) {
    const shown = shownColor();
    dialog.style.setProperty('--tray-hue', hue);
    dialog.style.setProperty('--tray-x', saturation);
    dialog.style.setProperty('--tray-y', 1 - brightness);
    dialog.style.setProperty('--tray-color', shown);
    hueInput.value = Math.round(hue);
    tray.setAttribute('aria-valuenow', Math.round(brightness * 100));
    tray.setAttribute('aria-valuetext', shown.toUpperCase());
    if (!keepCode) code.value = shown.toUpperCase();
    code.removeAttribute('aria-invalid');
    slots.querySelectorAll('[aria-pressed]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.color === shown));
    });
    paint(color);
    showStatus(message);
  }

  function choose(hex, options) {
    color = hex;
    readHsv(hex);
    refresh(options);
  }

  function chooseHsv() {
    color = hsvToHex();
    refresh();
  }

  function changeSlots(change) {
    change();
    renderSlots();
    refresh();
    slots.querySelector('.add button')?.focus();
  }

  function slotButton(slot, label, onClick) {
    const button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('aria-label', label);
    button.addEventListener('click', onClick);
    slot.append(button);
    return button;
  }

  function renderSlots() {
    slots.replaceChildren(...Array.from({ length: MAX_SLOTS }, (_, index) => {
      const slot = document.createElement('div');
      slot.className = 'color-slot';
      const preset = presets[index];
      if (preset) {
        slot.style.setProperty('--slot', preset);
        const use = slotButton(slot, `เลือกสี ${preset.toUpperCase()}`, () => choose(preset));
        use.title = preset.toUpperCase();
        use.dataset.color = preset;
        use.setAttribute('aria-pressed', 'false');
        const remove = slotButton(slot, `ลบสี ${preset.toUpperCase()}`, () => changeSlots(() => presets.splice(index, 1)));
        remove.className = 'slot-remove';
        remove.textContent = '×';
      } else if (index === presets.length) {
        slot.classList.add('add');
        const add = slotButton(slot, 'เก็บสีนี้ลงช่อง', () => {
          if (presets.includes(shownColor())) refresh({ message: 'มีสีนี้ในช่องแล้ว' });
          else changeSlots(() => presets.push(shownColor()));
        });
        add.title = 'เก็บสีนี้ลงช่อง';
        add.textContent = '+';
      } else {
        slot.classList.add('vacant');
      }
      return slot;
    }));
    count.textContent = `${presets.length} / ${MAX_SLOTS}`;
  }

  function pickFromTray(event) {
    const rect = tray.getBoundingClientRect();
    saturation = clamp((event.clientX - rect.left) / rect.width);
    brightness = 1 - clamp((event.clientY - rect.top) / rect.height);
    chooseHsv();
  }

  tray.addEventListener('pointerdown', event => {
    if (event.button !== 0) return;
    tray.setPointerCapture(event.pointerId);
    pickFromTray(event);
  });
  tray.addEventListener('pointermove', event => {
    if (tray.hasPointerCapture(event.pointerId)) pickFromTray(event);
  });
  tray.addEventListener('keydown', event => {
    const step = event.shiftKey ? 0.1 : 0.01;
    const move = {
      ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, step], ArrowDown: [0, -step],
    }[event.key];
    if (!move) return;
    event.preventDefault();
    saturation = clamp(saturation + move[0]);
    brightness = clamp(brightness + move[1]);
    chooseHsv();
  });
  hueInput.addEventListener('input', () => {
    hue = Number(hueInput.value);
    chooseHsv();
  });
  code.addEventListener('input', () => {
    const value = code.value.trim().toLowerCase().replace(/^#?/, '#');
    if (/^#[0-9a-f]{6}$/.test(value)) choose(value, { keepCode: true });
    else code.setAttribute('aria-invalid', 'true');
  });
  code.addEventListener('change', () => refresh());

  document.getElementById('open-field-color').addEventListener('click', () => {
    menu.hidePopover();
    color = savedColor;
    presets = [...savedPresets];
    readHsv(shownColor());
    renderSlots();
    refresh();
    dialog.showModal();
  });
  dialog.querySelectorAll('[data-action=close]').forEach(button => {
    button.addEventListener('click', () => dialog.close());
  });
  dialog.querySelector('[data-action=reset]').addEventListener('click', () => {
    color = '';
    readHsv(shownColor());
    refresh();
  });
  // Closing without saving drops the live preview.
  dialog.addEventListener('close', () => {
    paint(savedColor);
    gear.focus();
  });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy) return;
    busy = true;
    try {
      const response = await fetch(dialog.dataset.url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json', Accept: 'application/json',
          'X-CSRFToken': form.elements.csrfmiddlewaretoken.value,
        },
        body: JSON.stringify({ color, presets }),
      });
      // An expired session redirects to the HTML sign-in page, which fails to parse here.
      const result = await response.json();
      if (!response.ok) {
        showStatus(result.error);
        return;
      }
      savedColor = result.color;
      savedPresets = result.presets;
      dialog.close();
    } catch {
      showStatus('บันทึกไม่สำเร็จ กรุณาลองใหม่หรือเข้าสู่ระบบอีกครั้ง');
    } finally {
      busy = false;
    }
  });
})();
