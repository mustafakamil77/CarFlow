'use strict';

/**
 * Phone navigation drawer.
 *
 * On wide screens the sidebar is a fixed column and this does nothing. On
 * phones the "More" button in the bottom bar opens the sidebar as a drawer
 * from the start edge (the right in Arabic). Escape, the backdrop, the close
 * button or following a link closes it, and focus returns to the opener.
 */
(function () {
  const DESKTOP = window.matchMedia('(min-width: 768px)');
  const drawer = document.getElementById('sidebar');
  const backdrop = document.querySelector('[data-drawer-backdrop]');
  const openers = document.querySelectorAll('[data-drawer-open]');
  if (!drawer) return;

  let returnFocus = null;

  function isOpen() {
    return drawer.classList.contains('is-open');
  }

  function setOpen(open) {
    drawer.classList.toggle('is-open', open);
    if (backdrop) backdrop.hidden = !open;
    document.documentElement.style.overflow = open ? 'hidden' : '';
    openers.forEach((button) => button.setAttribute('aria-expanded', String(open)));
    if (open) {
      returnFocus = document.activeElement;
      const first = drawer.querySelector('[data-drawer-close]') || drawer.querySelector('a, button');
      if (first) first.focus();
    } else if (returnFocus && typeof returnFocus.focus === 'function') {
      returnFocus.focus();
      returnFocus = null;
    }
  }

  openers.forEach((button) => button.addEventListener('click', () => setOpen(!isOpen())));
  drawer.querySelectorAll('[data-drawer-close]').forEach((button) => {
    button.addEventListener('click', () => setOpen(false));
  });
  if (backdrop) backdrop.addEventListener('click', () => setOpen(false));

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && isOpen()) setOpen(false);
  });

  drawer.addEventListener('click', (event) => {
    if (!DESKTOP.matches && event.target.closest('a')) {
      returnFocus = null;
      setOpen(false);
    }
  });

  DESKTOP.addEventListener('change', (event) => {
    if (event.matches && isOpen()) {
      returnFocus = null;
      setOpen(false);
    }
  });
})();

/**
 * Ask before destructive form submits: <form data-confirm="Delete this?">.
 */
document.addEventListener('submit', (event) => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement) || !form.dataset.confirm) return;
  if (!window.confirm(form.dataset.confirm)) event.preventDefault();
});
