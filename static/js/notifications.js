'use strict';

/**
 * Notification bell: dropdown, unread badge refresh and Web Push opt-in.
 */
(function () {
  const root = document.querySelector('[data-notifications]');
  if (!root) return;

  const toggle = root.querySelector('[data-notifications-toggle]');
  const panel = root.querySelector('[data-notifications-panel]');
  const badge = root.querySelector('[data-notifications-badge]');
  const pushButton = root.querySelector('[data-push-enable]');
  const POLL_MS = 60 * 1000;

  function setOpen(open) {
    panel.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
  }

  toggle.addEventListener('click', (event) => {
    event.stopPropagation();
    setOpen(panel.hidden);
  });
  document.addEventListener('click', (event) => {
    if (!panel.hidden && !root.contains(event.target)) setOpen(false);
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !panel.hidden) {
      setOpen(false);
      toggle.focus();
    }
  });

  function showCount(count) {
    badge.hidden = !count;
    badge.textContent = count > 99 ? '99+' : String(count);
  }

  async function refreshCount() {
    if (document.visibilityState !== 'visible') return;
    try {
      const response = await fetch(root.dataset.unreadUrl, { headers: { Accept: 'application/json' }, credentials: 'same-origin' });
      if (response.ok) showCount((await response.json()).count || 0);
    } catch (error) {
      /* offline: keep the last count */
    }
  }
  setInterval(refreshCount, POLL_MS);
  document.addEventListener('visibilitychange', refreshCount);

  // ---- Web Push opt-in -------------------------------------------------
  const pushSupported = pushButton && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  if (!pushSupported) return;

  function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.content : '';
  }

  function keyToBytes(base64url) {
    const padding = '='.repeat((4 - (base64url.length % 4)) % 4);
    const raw = atob((base64url + padding).replace(/-/g, '+').replace(/_/g, '/'));
    return Uint8Array.from(raw, (c) => c.charCodeAt(0));
  }

  async function sendSubscription(subscription) {
    const response = await fetch(pushButton.dataset.subscribeUrl, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify(subscription),
    });
    if (!response.ok) throw new Error('subscribe failed: ' + response.status);
  }

  async function subscribe() {
    const registration = await navigator.serviceWorker.ready;
    let subscription = await registration.pushManager.getSubscription();
    if (!subscription) {
      subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: keyToBytes(pushButton.dataset.publicKey),
      });
    }
    await sendSubscription(subscription);
  }

  pushButton.addEventListener('click', async () => {
    pushButton.disabled = true;
    try {
      if ((await Notification.requestPermission()) === 'granted') {
        await subscribe();
        pushButton.hidden = true;
      }
    } catch (error) {
      console.warn('Push subscription failed', error);
    } finally {
      pushButton.disabled = false;
    }
  });

  const SYNC_KEY = 'carflow:push-synced';
  if (Notification.permission === 'granted') {
    // Keep the server in sync (new device, cleared subscription, new
    // language), once per session or after the language changes.
    const marker = document.documentElement.lang;
    if (sessionStorage.getItem(SYNC_KEY) !== marker) {
      subscribe()
        .then(() => sessionStorage.setItem(SYNC_KEY, marker))
        .catch((error) => console.warn('Push subscription refresh failed', error));
    }
  } else if (Notification.permission === 'default') {
    pushButton.hidden = false;
  }
})();
