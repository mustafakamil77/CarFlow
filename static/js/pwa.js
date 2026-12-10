'use strict';

/**
 * PWA client: registers the service worker and drives the install prompt.
 *
 * Install UI: render elements with [data-pwa-install] and the `hidden`
 * attribute; they are shown once the browser offers installation. A click
 * on [data-pwa-install-button] opens the prompt; [data-pwa-install-dismiss]
 * hides the install UI for 30 days.
 */
(function () {
  const script = document.currentScript;
  const swUrl = (script && script.dataset.swUrl) || '/sw.js';
  const DISMISS_KEY = 'carflow:pwa-install-dismissed';
  const LANG_KEY = 'carflow:pwa-lang';
  const DISMISS_DAYS = 30;
  let deferredPrompt = null;

  function installElements() {
    return document.querySelectorAll('[data-pwa-install]');
  }

  function dismissedRecently() {
    const at = Number(localStorage.getItem(DISMISS_KEY) || 0);
    return at && Date.now() - at < DISMISS_DAYS * 24 * 60 * 60 * 1000;
  }

  function setInstallVisible(visible) {
    installElements().forEach((element) => { element.hidden = !visible; });
  }

  if ('serviceWorker' in navigator && window.isSecureContext) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register(swUrl, { scope: '/' }).then(() => {
        // Keep the cached offline page in the language the user chose.
        const lang = document.documentElement.lang;
        if (localStorage.getItem(LANG_KEY) !== lang && navigator.serviceWorker.controller) {
          navigator.serviceWorker.controller.postMessage('refresh-offline');
          localStorage.setItem(LANG_KEY, lang);
        }
      }).catch((error) => console.warn('Service worker registration failed', error));
    });
  }

  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault();
    deferredPrompt = event;
    if (!dismissedRecently()) setInstallVisible(true);
  });

  window.addEventListener('appinstalled', () => {
    deferredPrompt = null;
    setInstallVisible(false);
  });

  document.addEventListener('click', (event) => {
    const dismiss = event.target.closest('[data-pwa-install-dismiss]');
    if (dismiss) {
      localStorage.setItem(DISMISS_KEY, String(Date.now()));
      setInstallVisible(false);
      return;
    }
    const trigger = event.target.closest('[data-pwa-install-button]');
    if (!trigger || !deferredPrompt) return;
    deferredPrompt.prompt();
    deferredPrompt.userChoice.finally(() => {
      deferredPrompt = null;
      setInstallVisible(false);
    });
  });

})();
