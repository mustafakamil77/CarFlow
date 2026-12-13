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
  const card = document.querySelector('[data-push-card]');
  if (!card) return; // push is not configured on the server

  const enableButtons = document.querySelectorAll('[data-push-enable]');
  const DISMISS_KEY = 'carflow:push-card-dismissed';
  const DISMISS_DAYS = 7;
  const SYNC_KEY = 'carflow:push-synced';

  /** state: ask, denied, ios, error, or null when nothing is left to do. */
  function showState(state) {
    const dismissedAt = Number(localStorage.getItem(DISMISS_KEY) || 0);
    const dismissed = Date.now() - dismissedAt < DISMISS_DAYS * 24 * 60 * 60 * 1000;
    card.hidden = !state || (dismissed && state !== 'error');
    card.querySelectorAll('[data-push-text]').forEach((text) => { text.hidden = text.dataset.pushText !== state; });
    enableButtons.forEach((button) => { button.hidden = state !== 'ask' && state !== 'error'; });
  }

  card.querySelector('[data-push-dismiss]').addEventListener('click', () => {
    localStorage.setItem(DISMISS_KEY, String(Date.now()));
    card.hidden = true;
  });

  if (!('serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window)) {
    // iPhone and iPad offer push only to apps on the home screen.
    const isApple = /iPhone|iPad|iPod/.test(navigator.userAgent)
      || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    showState(isApple && !navigator.standalone ? 'ios' : null);
    return;
  }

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
    const response = await fetch(card.dataset.subscribeUrl, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify(subscription),
    });
    if (!response.ok) throw new Error('subscribe failed: ' + response.status);
  }

  // Sent again for each session, language and user, so a shared phone
  // notifies whoever is logged in now.
  const syncMarker = document.documentElement.lang + ':' + card.dataset.user;

  async function subscribe() {
    const registration = await navigator.serviceWorker.ready;
    let subscription = await registration.pushManager.getSubscription();
    if (!subscription) {
      subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: keyToBytes(card.dataset.publicKey),
      });
    }
    await sendSubscription(subscription);
    sessionStorage.setItem(SYNC_KEY, syncMarker);
  }

  function showPermission() {
    const states = { granted: null, denied: 'denied', default: 'ask' };
    showState(states[Notification.permission]);
  }

  enableButtons.forEach((button) => button.addEventListener('click', async () => {
    enableButtons.forEach((other) => { other.disabled = true; });
    try {
      if ((await Notification.requestPermission()) === 'granted') await subscribe();
      showPermission();
    } catch (error) {
      console.warn('Push subscription failed', error);
      showState('error');
    } finally {
      enableButtons.forEach((other) => { other.disabled = false; });
    }
  }));

  showPermission();
  if (Notification.permission === 'granted' && sessionStorage.getItem(SYNC_KEY) !== syncMarker) {
    subscribe().catch((error) => {
      console.warn('Push subscription refresh failed', error);
      showState('error');
    });
  }
})();
