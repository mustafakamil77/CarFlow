'use strict';

/**
 * Dashboard: charts, activity filters and the export dialog.
 * The page itself is rendered by the server in the user's language; this
 * script reads its data from the json_script blocks.
 */
(function () {
  function readJson(id) {
    const element = document.getElementById(id);
    return element ? JSON.parse(element.textContent) : {};
  }

  const charts = readJson('dashboard-charts');
  const labels = readJson('dashboard-chart-labels');
  const rtl = document.documentElement.dir === 'rtl';
  const lang = document.documentElement.lang || 'ar';
  const ACCENT = '#1F4FD1';
  // Western digits in both languages, as on the rest of the site.
  const numbers = new Intl.NumberFormat(lang === 'ar' ? 'ar-u-nu-latn' : lang);

  // Replace a chart with a short note when it has nothing to show.
  function hasData(canvas, values) {
    if (!canvas) return false;
    if ((values || []).some((v) => Number(v) > 0)) return true;
    const note = document.createElement('p');
    note.className = 'flex h-full items-center justify-center rounded-[10px] bg-slate-50 text-sm text-slate-600';
    note.textContent = labels.empty || '';
    canvas.replaceWith(note);
    return false;
  }

  function initCharts() {
    if (typeof window.Chart === 'undefined') return;
    const Chart = window.Chart;
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.color = '#475569';
    Chart.defaults.locale = lang === 'ar' ? 'ar-u-nu-latn' : lang;

    const common = {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { rtl, textDirection: rtl ? 'rtl' : 'ltr' },
        tooltip: { rtl, textDirection: rtl ? 'rtl' : 'ltr' },
      },
      scales: {
        x: { grid: { display: false } },
        y: { beginAtZero: true, ticks: { precision: 0, callback: (v) => numbers.format(v) } },
      },
    };

    const inspections = charts.inspections_14d || {};
    const canvasInspections = document.getElementById('chart-inspections');
    if (hasData(canvasInspections, inspections.values)) {
      new Chart(canvasInspections, {
        type: 'line',
        data: {
          labels: (inspections.labels || []).map((d) => d.slice(5)),
          datasets: [{
            label: labels.inspections,
            data: inspections.values || [],
            borderColor: ACCENT,
            backgroundColor: 'rgba(31, 79, 209, 0.10)',
            fill: true,
            tension: 0.35,
            pointRadius: 2,
          }],
        },
        options: { ...common, plugins: { ...common.plugins, legend: { display: false } } },
      });
    }

    const top = charts.fuel_top_cost || {};
    const canvasTop = document.getElementById('chart-fuel-top');
    if (hasData(canvasTop, top.values)) {
      new Chart(canvasTop, {
        type: 'bar',
        data: {
          labels: top.labels || [],
          datasets: [{ label: labels.cost, data: top.values || [], backgroundColor: ACCENT, borderRadius: 6 }],
        },
        options: {
          ...common,
          indexAxis: 'y',
          plugins: { ...common.plugins, legend: { display: false } },
          scales: {
            x: { beginAtZero: true, reverse: rtl, ticks: { callback: (v) => numbers.format(v) } },
            y: { position: rtl ? 'right' : 'left', grid: { display: false } },
          },
        },
      });
    }

    const fuel = charts.fuel_6m || {};
    const canvasFuel = document.getElementById('chart-fuel-trend');
    if (hasData(canvasFuel, [...(fuel.cost || []), ...(fuel.liters || [])])) {
      new Chart(canvasFuel, {
        type: 'bar',
        data: {
          labels: fuel.labels || [],
          datasets: [
            { label: labels.cost, data: fuel.cost || [], backgroundColor: ACCENT, borderRadius: 6 },
            { label: labels.liters, data: fuel.liters || [], backgroundColor: '#F59E0B', borderRadius: 6 },
          ],
        },
        options: common,
      });
    }
  }

  function initActivityFilters() {
    const root = document.querySelector('[data-activity]');
    if (!root) return;
    const search = root.querySelector('[data-activity-search]');
    const type = root.querySelector('[data-activity-type]');
    const status = root.querySelector('[data-activity-status]');
    const empty = root.querySelector('[data-activity-empty]');
    const rows = Array.from(root.querySelectorAll('tbody tr[data-type]'));

    function apply() {
      const q = (search.value || '').trim().toLowerCase();
      let shown = 0;
      rows.forEach((row) => {
        const visible = (!type.value || row.dataset.type === type.value)
          && (!status.value || row.dataset.status === status.value)
          && (!q || row.dataset.plate.includes(q));
        row.hidden = !visible;
        if (visible) shown += 1;
      });
      if (empty) empty.hidden = shown > 0;
    }

    search.addEventListener('input', apply);
    type.addEventListener('change', apply);
    status.addEventListener('change', apply);
  }

  function initExportDialog() {
    document.querySelectorAll('[data-dialog-open]').forEach((button) => {
      const dialog = document.getElementById(button.dataset.dialogOpen);
      if (!dialog || typeof dialog.showModal !== 'function') return;
      button.addEventListener('click', () => dialog.showModal());
      dialog.addEventListener('click', (event) => {
        if (event.target === dialog) dialog.close('cancel');
      });
    });

    const form = document.querySelector('[data-export-form]');
    if (!form) return;
    const dialog = form.closest('dialog');
    dialog.addEventListener('close', () => {
      if (dialog.returnValue !== 'download') return;
      const params = new URLSearchParams();
      const region = form.elements.region.value;
      const format = form.elements.format.value;
      if (region) params.set('region', region);
      let base = form.dataset.pdfUrl;
      if (format !== 'pdf') {
        base = form.dataset.exportUrl;
        params.set('format', format);
      }
      const query = params.toString();
      window.location.href = query ? `${base}?${query}` : base;
    });
  }

  function start() {
    initActivityFilters();
    initExportDialog();
    initCharts();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
