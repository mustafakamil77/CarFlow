'use strict';

/**
 * Compress photos in the browser before upload.
 *
 * <form data-image-compress data-max-kb="150" data-msg-…> : every file input
 * inside a [data-image-field] block is checked (JPEG/PNG only), shrunk to a
 * JPEG under the limit, and previewed. Messages come from the form's data
 * attributes so they are translated by the server:
 *   data-msg-type, data-msg-working, data-msg-size ({size}),
 *   data-msg-compressed ({size}, {width}, {height}), data-msg-too-big,
 *   data-msg-failed, data-msg-wait.
 */
(function () {
  const ALLOWED = new Set(['image/jpeg', 'image/png']);

  function format(template, values) {
    return (template || '').replace(/\{(\w+)\}/g, (_, key) => (key in values ? values[key] : ''));
  }

  function toBlob(canvas, quality) {
    return new Promise((resolve, reject) => {
      canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('toBlob failed'))), 'image/jpeg', quality);
    });
  }

  function load(file) {
    if ('createImageBitmap' in window) return createImageBitmap(file);
    return new Promise((resolve, reject) => {
      const img = new Image();
      const url = URL.createObjectURL(file);
      img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
      img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('load failed')); };
      img.src = url;
    });
  }

  function draw(source, maxSide) {
    const scale = Math.min(1, maxSide / Math.max(source.width, source.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(source.width * scale));
    canvas.height = Math.max(1, Math.round(source.height * scale));
    canvas.getContext('2d', { alpha: false }).drawImage(source, 0, 0, canvas.width, canvas.height);
    return canvas;
  }

  async function compress(file, maxBytes) {
    const bitmap = await load(file);
    let canvas = draw(bitmap, 1600);
    if (typeof bitmap.close === 'function') bitmap.close();
    let quality = 0.86;
    let blob = await toBlob(canvas, quality);
    while (blob.size > maxBytes && quality > 0.4) {
      quality -= 0.06;
      blob = await toBlob(canvas, quality);
    }
    while (blob.size > maxBytes && Math.max(canvas.width, canvas.height) > 640) {
      canvas = draw(canvas, Math.round(Math.max(canvas.width, canvas.height) * 0.85));
      quality = 0.84;
      blob = await toBlob(canvas, quality);
      while (blob.size > maxBytes && quality > 0.4) {
        quality -= 0.06;
        blob = await toBlob(canvas, quality);
      }
    }
    return { blob, width: canvas.width, height: canvas.height };
  }

  function init(form) {
    const msg = form.dataset;
    const maxBytes = Number(msg.maxKb || 150) * 1024;
    const pending = new Set();

    form.querySelectorAll('[data-image-field]').forEach((block) => {
      const input = block.querySelector('input[type="file"]');
      const error = block.querySelector('[data-error]');
      const preview = block.querySelector('[data-preview]');
      const meta = block.querySelector('[data-meta]');
      if (!input) return;
      let previewUrl = null;

      function show(element, text) {
        if (!element) return;
        element.textContent = text || '';
        element.hidden = !text;
      }
      function setPreview(file) {
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        previewUrl = file ? URL.createObjectURL(file) : null;
        if (preview) {
          if (previewUrl) preview.src = previewUrl; else preview.removeAttribute('src');
          preview.hidden = !previewUrl;
        }
      }
      function fail(text) {
        input.value = '';
        setPreview(null);
        show(meta, '');
        show(error, text);
      }

      input.addEventListener('change', async () => {
        show(error, '');
        const file = input.files && input.files[0];
        if (!file) { setPreview(null); show(meta, ''); return; }
        if (!ALLOWED.has(file.type)) { fail(msg.msgType); return; }
        if (file.size <= maxBytes) {
          setPreview(file);
          show(meta, format(msg.msgSize, { size: Math.round(file.size / 1024) }));
          return;
        }
        pending.add(input);
        show(meta, msg.msgWorking);
        try {
          const { blob, width, height } = await compress(file, maxBytes);
          if (blob.size > maxBytes) { fail(msg.msgTooBig); return; }
          const name = (file.name || 'photo').replace(/\.[^/.]+$/, '') + '.jpg';
          const compressed = new File([blob], name, { type: 'image/jpeg' });
          const transfer = new DataTransfer();
          transfer.items.add(compressed);
          input.files = transfer.files;
          setPreview(compressed);
          show(meta, format(msg.msgCompressed, { size: Math.round(compressed.size / 1024), width, height }));
        } catch (_error) {
          fail(msg.msgFailed);
        } finally {
          pending.delete(input);
        }
      });
    });

    form.addEventListener('submit', (event) => {
      if (!pending.size) return;
      event.preventDefault();
      const input = pending.values().next().value;
      const error = input.closest('[data-image-field]').querySelector('[data-error]');
      if (error) { error.textContent = msg.msgWait || ''; error.hidden = false; }
    });
  }

  document.querySelectorAll('form[data-image-compress]').forEach(init);
})();
