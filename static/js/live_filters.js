'use strict';

/**
 * Live list filters.
 *
 * <form data-live-filter data-results="#id" data-count="#id"> reloads the
 * results through the same URL with ?ajax=1 (the view answers JSON
 * {html, count}) whenever a filter changes, keeps the address bar in step,
 * and handles pagination links inside the results. Without JavaScript the
 * form still works as a normal GET form.
 */
(function () {
  function init(form) {
    const results = document.querySelector(form.dataset.results);
    const count = document.querySelector(form.dataset.count);
    if (!results) return;
    let timer = null;
    let controller = null;

    function params(extra) {
      const query = new URLSearchParams();
      for (const [key, value] of new FormData(form).entries()) {
        if (String(value).trim() !== '') query.append(key, value);
      }
      if (extra) Object.entries(extra).forEach(([k, v]) => query.set(k, v));
      return query;
    }

    async function load(extra) {
      if (controller) controller.abort();
      controller = new AbortController();
      const query = params(extra);
      const visible = query.toString();
      query.set('ajax', '1');
      results.setAttribute('aria-busy', 'true');
      try {
        const response = await fetch(`${window.location.pathname}?${query}`, {
          headers: { 'X-Requested-With': 'XMLHttpRequest' },
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(String(response.status));
        const data = await response.json();
        results.innerHTML = data.html || '';
        if (count) count.textContent = String(data.count ?? 0);
        window.history.replaceState({}, '', visible ? `${window.location.pathname}?${visible}` : window.location.pathname);
      } catch (error) {
        if (error.name !== 'AbortError') form.submit();
      } finally {
        results.removeAttribute('aria-busy');
      }
    }

    function later() {
      clearTimeout(timer);
      timer = setTimeout(() => load(), 250);
    }

    form.addEventListener('change', later);
    form.addEventListener('input', (event) => {
      if (event.target.matches('input[type="search"], input[type="text"]')) later();
    });
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      load();
    });
    form.querySelectorAll('[data-filter-reset]').forEach((button) => {
      button.addEventListener('click', () => {
        form.querySelectorAll('input[type="checkbox"]').forEach((box) => { box.checked = false; });
        form.querySelectorAll('input[type="search"], input[type="text"]').forEach((input) => { input.value = ''; });
        form.querySelectorAll('select').forEach((select) => { select.selectedIndex = 0; });
        load();
      });
    });
    results.addEventListener('click', (event) => {
      const link = event.target.closest('a[href^="?"]');
      if (!link) return;
      const page = new URL(link.getAttribute('href'), window.location.href).searchParams.get('page');
      if (!page) return;
      event.preventDefault();
      load({ page }).then(() => results.scrollIntoView({ block: 'start' }));
    });
  }

  document.querySelectorAll('form[data-live-filter]').forEach(init);
})();
