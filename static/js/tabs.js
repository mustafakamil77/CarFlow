'use strict';

/**
 * Accessible tabs.
 *
 * <div data-tabs> holds a [role=tablist] of [role=tab] buttons, each with
 * aria-controls naming a [role=tabpanel]. Without JavaScript every panel
 * stays visible. The open tab follows the address hash (#tab-id), so links
 * and the back button work. Arrow keys, Home and End move between tabs.
 */
(function () {
  function init(root) {
    const tabs = Array.from(root.querySelectorAll('[role="tab"]'));
    const panels = tabs.map((tab) => document.getElementById(tab.getAttribute('aria-controls')));
    if (!tabs.length) return;

    function select(index, focus) {
      tabs.forEach((tab, i) => {
        const selected = i === index;
        tab.setAttribute('aria-selected', String(selected));
        tab.tabIndex = selected ? 0 : -1;
        if (panels[i]) panels[i].hidden = !selected;
      });
      if (focus) tabs[index].focus();
    }

    function fromHash() {
      const id = window.location.hash.slice(1);
      const index = tabs.findIndex((tab) => tab.id === id || tab.getAttribute('aria-controls') === id);
      return index >= 0 ? index : 0;
    }

    tabs.forEach((tab, index) => {
      tab.addEventListener('click', () => {
        select(index, false);
        window.history.replaceState(null, '', `#${tab.id}`);
      });
      tab.addEventListener('keydown', (event) => {
        const rtl = document.documentElement.dir === 'rtl';
        const next = rtl ? 'ArrowLeft' : 'ArrowRight';
        const previous = rtl ? 'ArrowRight' : 'ArrowLeft';
        let target = null;
        if (event.key === next) target = (index + 1) % tabs.length;
        else if (event.key === previous) target = (index - 1 + tabs.length) % tabs.length;
        else if (event.key === 'Home') target = 0;
        else if (event.key === 'End') target = tabs.length - 1;
        if (target === null) return;
        event.preventDefault();
        select(target, true);
        window.history.replaceState(null, '', `#${tabs[target].id}`);
      });
    });

    root.classList.add('is-ready');
    select(fromHash(), false);
    window.addEventListener('hashchange', () => select(fromHash(), false));
  }

  document.querySelectorAll('[data-tabs]').forEach(init);
})();
