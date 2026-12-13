'use strict';

/**
 * Maintenance mobile app (central and branch pages).
 *
 * The list always mirrors the server: every load replaces the rows on screen
 * (matched by id) instead of adding to them, so a request cannot show twice.
 * All request text comes from people, including the public QR form, and is
 * escaped before it goes into HTML.
 */
(function () {
  const MM = window.MM;
  if (!MM) return;

  const TABS = ['incoming', 'active', 'completed'];
  const POLL_MS = 5000;

  const STATUS_META = {
    new: { label: 'جديد', tone: 'bg-amber-50 text-amber-700 border-amber-200', dot: 'bg-amber-500', tab: 'incoming' },
    approved: { label: 'معتمد', tone: 'bg-brand/10 text-brand border-brand/20', dot: 'bg-brand', tab: 'active' },
    in_progress: { label: 'قيد التنفيذ', tone: 'bg-sky-50 text-sky-700 border-sky-200', dot: 'bg-sky-500', tab: 'active' },
    completed: { label: 'مكتمل', tone: 'bg-emerald-50 text-emerald-700 border-emerald-200', dot: 'bg-emerald-500', tab: 'completed' },
    rejected: { label: 'مرفوض', tone: 'bg-rose-50 text-rose-700 border-rose-200', dot: 'bg-rose-500', tab: 'completed' },
  };

  const EMPTY_TEXT = {
    incoming: 'لا توجد طلبات واردة حالياً.',
    active: 'لا توجد طلبات نشطة حالياً.',
    completed: 'لا توجد طلبات مكتملة حالياً.',
  };

  // Buttons for each status; the first is the main one.
  const ACTIONS = {
    new: ['approve', 'reject'],
    approved: ['start', 'reject'],
    in_progress: ['complete', 'details'],
    completed: ['reopen', 'details'],
    rejected: ['reopen', 'details'],
  };
  const ACTION_META = {
    approve: { label: 'موافقة', icon: 'fa-check', cls: 'bg-emerald-600 text-white', done: 'تمت الموافقة على الطلب بنجاح.' },
    reject: { label: 'رفض', icon: 'fa-ban', cls: 'bg-rose-600 text-white', done: 'تم رفض الطلب بنجاح.' },
    start: { label: 'بدء التنفيذ', icon: 'fa-play', cls: 'bg-brand text-white', done: 'تم البدء بتنفيذ الطلب.' },
    complete: { label: 'إكمال', icon: 'fa-check-double', cls: 'bg-emerald-600 text-white', done: 'تم تأكيد إكمال الصيانة بنجاح.' },
    reopen: { label: 'إعادة فتح', icon: 'fa-rotate-right', cls: 'bg-brand text-white', done: 'تمت إعادة فتح الطلب.' },
    details: { label: 'تفاصيل', icon: 'fa-eye', cls: 'border border-slate-200 text-slate-700 bg-white' },
  };

  const state = {
    tab: tabFromHash(),
    pages: 1,
    hasMore: false,
    query: '',
    version: null,
    loadId: 0, // only the newest load may touch the list
    loading: false,
    items: new Map(),
    busy: new Set(), // ids with an action on its way to the server
    detailId: null,
    rejectItem: null,
    completeItem: null,
  };

  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => Array.from(document.querySelectorAll(selector));
  const listEl = $('#feedList');

  function tabFromHash() {
    const name = window.location.hash.replace('#/', '').trim();
    return TABS.includes(name) ? name : 'incoming';
  }

  function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, (char) => `&#${char.charCodeAt(0)};`);
  }

  function formatDate(iso) {
    if (!iso) return '—';
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return '—';
    const pad = (number) => String(number).padStart(2, '0');
    return `${date.getFullYear()}/${pad(date.getMonth() + 1)}/${pad(date.getDate())} · ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }

  const formatKm = (value) => `${Number(value || 0).toLocaleString('en-US')} كم`;
  const statusMeta = (status) => STATUS_META[status] || STATUS_META.new;

  function mapsUrl(target) {
    const place = target.lat && target.lng ? `${target.lat},${target.lng}` : target.address;
    return place ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(place)}` : '';
  }

  // ---------------------------------------------------------------- counters

  function showCounts(counts) {
    TABS.forEach((tab) => {
      const count = counts[tab] || 0;
      $$(`[data-tab-badge="${tab}"]`).forEach((badge) => {
        badge.textContent = count;
        badge.classList.toggle('hidden', count < 1);
      });
    });
  }

  function applyFeedState(response) {
    state.version = response.version;
    showCounts({
      incoming: response.incoming_count,
      active: response.active_count,
      completed: response.completed_count,
    });
  }

  // -------------------------------------------------------------------- feed

  function fetchPage(page) {
    const params = new URLSearchParams({ scope: MM.scope, tab: state.tab, page });
    if (state.query) params.set('q', state.query);
    return window.requestJson(`${MM.endpoints.feed}?${params}`);
  }

  /** Reload every page on screen and make the list match the answer. */
  async function refresh({ quiet = false } = {}) {
    const loadId = ++state.loadId;
    state.loading = true;
    if (!quiet) {
      $('#feedEmpty').classList.add('hidden');
      $('#feedStatus').classList.remove('hidden');
    }
    try {
      const pages = Array.from({ length: state.pages }, (_, index) => fetchPage(index + 1));
      const responses = await Promise.all(pages);
      if (loadId !== state.loadId) return;
      state.hasMore = responses[responses.length - 1].has_more;
      applyFeedState(responses[0]);
      showItems(responses.flatMap((response) => response.items));
    } catch (error) {
      if (loadId === state.loadId && !quiet) window.toast(error.message, 'error');
    } finally {
      if (loadId === state.loadId) {
        state.loading = false;
        $('#feedStatus').classList.add('hidden');
        loadMoreIfNeeded();
      }
    }
  }

  async function loadMore() {
    const loadId = ++state.loadId;
    state.loading = true;
    try {
      const response = await fetchPage(state.pages + 1);
      if (loadId !== state.loadId) return;
      state.pages += 1;
      state.hasMore = response.has_more;
      showItems([...state.items.values(), ...response.items]);
    } catch (error) {
      if (loadId !== state.loadId) return;
      state.hasMore = false; // stop retrying; the next refresh sets it again
      window.toast(error.message, 'error');
    } finally {
      if (loadId === state.loadId) {
        state.loading = false;
        loadMoreIfNeeded();
      }
    }
  }

  function loadMoreIfNeeded() {
    if (!state.hasMore || state.loading) return;
    if ($('#feedSentinel').getBoundingClientRect().top < window.innerHeight + 400) loadMore();
  }

  /** Show exactly these items, in this order; unchanged cards are kept. */
  function showItems(items) {
    const oldCards = new Map(Array.from(listEl.children, (card) => [card.dataset.requestId, card]));
    state.items = new Map(items.map((item) => [String(item.id), item]));
    const cards = Array.from(state.items.values(), (item) => {
      const content = JSON.stringify(item);
      const old = oldCards.get(String(item.id));
      if (old && old.content === content) return old;
      const card = buildCard(item);
      card.content = content;
      return card;
    });
    const unchanged = cards.length === listEl.children.length
      && cards.every((card, index) => card === listEl.children[index]);
    if (!unchanged) listEl.replaceChildren(...cards);
    showEmptyText();
  }

  function showEmptyText() {
    $('#feedEmpty').classList.toggle('hidden', state.items.size > 0);
    $('#feedEmptyText').textContent = state.query ? 'لا توجد نتائج مطابقة لكلمة البحث.' : EMPTY_TEXT[state.tab];
  }

  function removeItem(id) {
    state.items.delete(String(id));
    const card = Array.from(listEl.children).find((child) => child.dataset.requestId === String(id));
    if (card) card.remove();
    showEmptyText();
  }

  function clearAndLoad() {
    state.pages = 1;
    state.hasMore = false;
    state.items.clear();
    listEl.replaceChildren();
    refresh();
  }

  function markTab() {
    $$('[data-tab-btn]').forEach((button) => {
      const active = button.dataset.tabBtn === state.tab;
      button.dataset.tabActive = active;
      button.setAttribute('aria-current', active ? 'page' : 'false');
    });
  }

  function setTab(tab) {
    if (state.tab === tab) return;
    state.tab = tab;
    window.location.hash = `#/${tab}`;
    markTab();
    window.scrollTo(0, 0);
    clearAndLoad();
  }

  // ------------------------------------------------------------------- cards

  function buildCard(item) {
    const meta = statusMeta(item.status);
    const target = item.target || {};
    const icon = target.kind === 'branch' ? 'fa-store' : 'fa-car';
    const photos = (item.images || []).length;
    const card = document.createElement('li');
    card.dataset.requestId = item.id;
    card.className = 'rounded-xl bg-white border border-slate-200 overflow-hidden fade-in';
    card.innerHTML = `
      <article class="p-3 cursor-pointer">
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0 flex-1">
            <div class="flex flex-wrap items-center gap-2">
              <span class="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold border ${meta.tone}">
                <span class="h-1.5 w-1.5 rounded-full ${meta.dot}"></span><span>${meta.label}</span>
              </span>
              <span class="text-[11px] text-muted inline-flex items-center gap-1"><i class="fa-regular fa-clock text-[10px]"></i>${formatDate(item.created_at)}</span>
            </div>
            <h3 class="mt-1.5 font-semibold text-slate-900 line-clamp-2 text-[15px] leading-snug">${esc(item.title || 'طلب صيانة')}</h3>
          </div>
          <div class="shrink-0 h-8 w-8 rounded-lg bg-slate-100 text-brand inline-flex items-center justify-center"><i class="fa-solid ${icon} text-sm"></i></div>
        </div>
        <div class="mt-2 text-sm text-slate-700 line-clamp-2 leading-relaxed">${esc(item.description)}</div>
        <div class="mt-2.5 flex items-center justify-between gap-2 text-xs">
          <div class="min-w-0 flex items-center gap-1.5 text-slate-600">
            <i class="fa-solid ${icon} text-muted text-[11px]"></i><span class="truncate font-medium">${esc(target.label || '—')}</span>
          </div>
          <div class="shrink-0 inline-flex items-center gap-2 text-muted">
            ${photos ? `<span class="inline-flex items-center gap-1"><i class="fa-solid fa-camera text-[11px]"></i>${photos}</span>` : ''}
            ${item.odometer ? `<span class="inline-flex items-center gap-1"><i class="fa-solid fa-gauge text-[11px]"></i>${formatKm(item.odometer)}</span>` : ''}
          </div>
        </div>
      </article>
      <div class="px-3 pb-3 flex items-stretch gap-2" data-feed-actions></div>`;
    card.querySelector('article').addEventListener('click', () => openDetail(item));
    showActions(card.querySelector('[data-feed-actions]'), item, ACTIONS[item.status] || []);
    return card;
  }

  function showActions(container, item, names) {
    container.replaceChildren(...names.map((name) => {
      const meta = ACTION_META[name];
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.action = name;
      button.dataset.itemId = item.id;
      button.disabled = state.busy.has(String(item.id));
      button.className = `flex-1 h-11 rounded-lg text-xs font-semibold inline-flex items-center justify-center gap-1 disabled:opacity-50 ${meta.cls}`;
      button.innerHTML = `<i class="fa-solid ${meta.icon}"></i><span>${meta.label}</span>`;
      button.addEventListener('click', () => {
        if (name === 'details') openDetail(item);
        else if (name === 'reject') openReject(item);
        else if (name === 'complete') openComplete(item);
        else runAction(name, item);
      });
      return button;
    }));
  }

  // ----------------------------------------------------------------- actions

  function setBusy(id, busy) {
    if (busy) state.busy.add(String(id));
    else state.busy.delete(String(id));
    $$('[data-action]').forEach((button) => {
      if (button.dataset.itemId === String(id)) button.disabled = busy;
    });
  }

  /** Send the action; on success the card leaves the tab at once. */
  async function runAction(name, item, payload = {}) {
    const id = String(item.id);
    if (state.busy.has(id)) return false;
    setBusy(id, true);
    const endpoint = item.is_pending_report ? MM.endpoints.pendingAction : MM.endpoints.action;
    const url = endpoint.replace('999999', item.is_pending_report ? item.pending_pk : id).replace('ACTIONX', name);
    try {
      const response = await window.requestJson(url, { method: 'POST', body: { scope: MM.scope, ...payload } });
      state.loadId += 1; // drop a list that was requested before the action
      const rejectedReport = response.item._pending_action_done === 'rejected';
      if (rejectedReport || statusMeta(response.item.status).tab !== state.tab) removeItem(id);
      if (state.detailId === id) closeDetail();
      window.toast(ACTION_META[name].done, 'success');
      return true;
    } catch (error) {
      if (error.status === 404) {
        // Someone else handled it first.
        state.loadId += 1;
        removeItem(id);
        if (state.detailId === id) closeDetail();
        window.toast('تمت معالجة هذا الطلب من قبل.', 'error');
        return true;
      }
      window.toast(error.message, 'error');
      return false;
    } finally {
      setBusy(id, false);
      refresh({ quiet: true });
    }
  }

  // ------------------------------------------------------------ detail sheet

  async function openDetail(item) {
    const id = String(item.id);
    state.detailId = id;
    renderDetail(item);
    $('#detailSheet').classList.remove('hidden');
    if (item.is_pending_report) return;
    try {
      const response = await window.requestJson(`${MM.endpoints.detail.replace('999999', id)}?scope=${MM.scope}`);
      if (state.detailId === id) renderDetail(response.item);
    } catch (error) {
      if (state.detailId === id) window.toast(error.message, 'error');
    }
  }

  function closeDetail() {
    state.detailId = null;
    $('#detailSheet').classList.add('hidden');
  }

  function setLink(link, href) {
    if (href) link.href = href;
    else link.removeAttribute('href');
    link.classList.toggle('pointer-events-none', !href);
    link.classList.toggle('opacity-50', !href);
  }

  function showNote(wrap, textEl, text) {
    $(wrap).classList.toggle('hidden', !text);
    $(textEl).textContent = text || '';
  }

  function renderDetail(item) {
    const meta = statusMeta(item.status);
    const target = item.target || {};
    const client = item.client || {};
    const isBranch = target.kind === 'branch';

    const badge = $('#detailStatusBadge');
    badge.className = `inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold border ${meta.tone}`;
    badge.firstElementChild.className = `h-2 w-2 rounded-full ${meta.dot}`;
    $('[data-detail-status]').textContent = meta.label;
    $('#detailTitle').textContent = item.title || 'طلب صيانة';

    const facts = [['fa-regular fa-clock', `أنشئ في: ${formatDate(item.created_at)}`]];
    if (item.approved_at) facts.push(['fa-solid fa-circle-check text-emerald-500', `اعتمد في: ${formatDate(item.approved_at)}`]);
    if (item.completed_at) facts.push(['fa-solid fa-flag-checkered text-emerald-500', `أُكمل في: ${formatDate(item.completed_at)}`]);
    if (item.days_in_maintenance) facts.push(['fa-solid fa-calendar-day', `مدّة الصيانة (أيام): ${item.days_in_maintenance}`]);
    $('#detailMeta').innerHTML = facts
      .map(([icon, text]) => `<span class="inline-flex items-center gap-1"><i class="${icon} text-[10px]"></i>${esc(text)}</span>`)
      .join('');

    const icon = $('#detailTargetIcon');
    icon.className = `h-11 w-11 shrink-0 rounded-2xl bg-white border border-slate-200 flex items-center justify-center ${isBranch ? 'text-indigo-500' : 'text-brand'}`;
    icon.firstElementChild.className = `fa-solid ${isBranch ? 'fa-store' : 'fa-car'} text-lg`;
    $('#detailTargetLabel').textContent = [isBranch ? 'الفرع' : 'السيارة', target.region].filter(Boolean).join(' · ');
    $('#detailTargetName').textContent = target.label || '—';
    $('#detailTargetSub').textContent = [target.subtitle, target.department].filter(Boolean).join(' · ');
    $('#detailClientName').textContent = client.name || '—';
    $('#detailOdometer').textContent = item.odometer ? formatKm(item.odometer) : '—';
    $('#detailDescription').textContent = item.description || 'لا يوجد وصف مفصّل.';

    setLink($('#detailCallLink'), client.phone ? `tel:${client.phone}` : '');
    setLink($('#detailMapsLink'), mapsUrl(target));
    showNote('#detailRejectionWrap', '#detailRejectionReason', item.rejection_reason);
    showNote('#detailCompletionWrap', '#detailCompletionComment', item.completion_comment);

    const photos = item.images || [];
    $('#detailImagesWrap').classList.toggle('hidden', !photos.length);
    $('#detailImages').innerHTML = photos
      .map((photo) => `<a href="${esc(photo.url)}" target="_blank" rel="noopener" class="aspect-square rounded-2xl overflow-hidden border border-slate-100 bg-slate-50 inline-block"><img src="${esc(photo.url)}" alt="" loading="lazy" decoding="async" class="w-full h-full object-cover"></a>`)
      .join('');

    showActions($('#detailActions'), item, (ACTIONS[item.status] || []).filter((name) => name !== 'details'));
  }

  // ------------------------------------------------------- reject / complete

  const itemSubtitle = (item) => [item.title, item.target && item.target.label].filter(Boolean).join(' · ');

  function openReject(item) {
    state.rejectItem = item;
    $('#rejectModalSubtitle').textContent = itemSubtitle(item);
    $('#rejectReasonInput').value = '';
    $('#rejectModal').classList.remove('hidden');
    $('#rejectReasonInput').focus();
  }

  function closeReject() {
    state.rejectItem = null;
    $('#rejectModal').classList.add('hidden');
  }

  function openComplete(item) {
    state.completeItem = item;
    $('#completeModalSubtitle').textContent = itemSubtitle(item);
    $('#completeCommentInput').value = item.completion_comment || '';
    $('#completeModal').classList.remove('hidden');
  }

  function closeComplete() {
    state.completeItem = null;
    $('#completeModal').classList.add('hidden');
  }

  /** On failure the dialog stays open with the text the user typed. */
  async function submitDialog(event, name, item, payload, button, close) {
    event.preventDefault();
    if (!item) return;
    button.disabled = true;
    const done = await runAction(name, item, payload);
    button.disabled = false;
    if (done) close();
  }

  // ------------------------------------------------------------ live updates

  let pollTimer = null;

  async function poll() {
    if (state.loading || state.busy.size) return;
    const loadId = state.loadId;
    try {
      const params = new URLSearchParams({ scope: MM.scope, counts_only: 1 });
      const response = await window.requestJson(`${MM.endpoints.feed}?${params}`);
      if (loadId === state.loadId && response.version !== state.version) refresh({ quiet: true });
    } catch (error) {
      // Offline for a moment: the next poll tries again.
    }
  }

  function setPolling(on) {
    clearInterval(pollTimer);
    pollTimer = on ? setInterval(poll, POLL_MS) : null;
  }

  // ------------------------------------------------------------------- start

  $$('[data-tab-btn]').forEach((button) => button.addEventListener('click', () => setTab(button.dataset.tabBtn)));
  window.addEventListener('hashchange', () => setTab(tabFromHash()));

  let searchTimer = null;
  $('#feedSearch').addEventListener('input', (event) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      const query = event.target.value.trim();
      if (query === state.query) return;
      state.query = query;
      clearAndLoad();
    }, 320);
  });

  $$('[data-detail-close], [data-detail-overlay]').forEach((el) => el.addEventListener('click', closeDetail));
  $$('[data-reject-close], [data-reject-overlay]').forEach((el) => el.addEventListener('click', closeReject));
  $$('[data-complete-close], [data-complete-overlay]').forEach((el) => el.addEventListener('click', closeComplete));
  $('#rejectForm').addEventListener('submit', (event) => submitDialog(
    event, 'reject', state.rejectItem, { reason: $('#rejectReasonInput').value.trim() }, $('#rejectSubmitBtn'), closeReject,
  ));
  $('#completeForm').addEventListener('submit', (event) => submitDialog(
    event, 'complete', state.completeItem, { comment: $('#completeCommentInput').value.trim() }, $('#completeSubmitBtn'), closeComplete,
  ));
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    if (state.rejectItem) closeReject();
    else if (state.completeItem) closeComplete();
    else if (state.detailId) closeDetail();
  });

  window.addEventListener('scroll', loadMoreIfNeeded, { passive: true });
  document.addEventListener('visibilitychange', () => {
    setPolling(!document.hidden);
    if (!document.hidden) poll();
  });

  markTab();
  refresh();
  setPolling(true);
})();
