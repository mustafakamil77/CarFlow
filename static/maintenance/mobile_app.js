(function () {
    if (!window.MM) return;

    var STATUS_META = {
        new:        { label: "جديد",           tone: "bg-amber-50 text-amber-700 border-amber-200", dot: "bg-amber-500" },
        approved:   { label: "معتمد",          tone: "bg-brand/10 text-brand border-brand/20", dot: "bg-brand" },
        in_progress:{ label: "قيد التنفيذ",   tone: "bg-sky-50 text-sky-700 border-sky-200", dot: "bg-sky-500" },
        completed:  { label: "مكتمل",          tone: "bg-emerald-50 text-emerald-700 border-emerald-200", dot: "bg-emerald-500" },
        rejected:   { label: "مرفوض",          tone: "bg-rose-50 text-rose-700 border-rose-200", dot: "bg-rose-500" },
    };

    var state = {
        tab: getInitialTab(),
        page: 1,
        hasMore: true,
        query: "",
        loading: false,
        detail: null,
        cache: {},
    };

    function getInitialTab(){
        var hash = (window.location.hash || "").replace("#/", "").trim();
        if (["incoming","active","completed"].indexOf(hash) >= 0) return hash;
        return "incoming";
    }

    function qs(name){ return document.querySelector(name); }
    function qsa(name){ return Array.prototype.slice.call(document.querySelectorAll(name)); }

    function formatDate(iso){
        if(!iso) return "—";
        try{
            var d = new Date(iso);
            if (isNaN(d.getTime())) return iso;
            var pad = function(n){ return n < 10 ? "0"+n : ""+n; };
            return d.getFullYear() + "/" + pad(d.getMonth()+1) + "/" + pad(d.getDate()) + " · " + pad(d.getHours()) + ":" + pad(d.getMinutes());
        }catch(e){ return iso; }
    }

    function statusMeta(status){ return STATUS_META[status] || STATUS_META.new; }

    function updateBadgeCounts(){
        var inc = qs('[data-counter-role="counterIncoming"] [data-count]');
        var act = qs('[data-counter-role="counterActive"] [data-count]');
        var cmp = qs('[data-counter-role="counterCompleted"] [data-count]');
        if(inc) inc.textContent = window.MM.incomingCount;
        if(act) act.textContent = window.MM.activeCount;
        if(cmp) cmp.textContent = window.MM.completedCount;
        qsa('[data-tab-badge="incoming"]').forEach(function(el){
            if(window.MM.incomingCount > 0){ el.textContent = window.MM.incomingCount; el.classList.remove("hidden"); } else { el.classList.add("hidden"); }
        });
        qsa('[data-tab-badge="active"]').forEach(function(el){
            if(window.MM.activeCount > 0){ el.textContent = window.MM.activeCount; el.classList.remove("hidden"); } else { el.classList.add("hidden"); }
        });
        qsa('[data-tab-badge="completed"]').forEach(function(el){
            if(window.MM.completedCount > 0){ el.textContent = window.MM.completedCount; el.classList.remove("hidden"); } else { el.classList.add("hidden"); }
        });
    }

    function setTab(tab){
        if (state.tab === tab) return;
        state.tab = tab;
        state.page = 1;
        state.hasMore = true;
        qs('#feedList').innerHTML = "";
        window.location.hash = "#/" + tab;
        qsa('[data-tab-btn]').forEach(function(btn){
            var active = btn.getAttribute('data-tab-btn') === tab;
            btn.classList.toggle('!text-slate-900', active);
            btn.classList.toggle('!text-slate-500', !active);
            btn.classList.toggle('bg-slate-100', active);
        });
        loadFeed(true);
    }

    function loadFeed(reset){
        if (state.loading) return Promise.resolve();
        state.loading = true;
        var statusEl = qs('#feedStatus');
        var emptyEl = qs('#feedEmpty');
        var listEl = qs('#feedList');
        if (reset) listEl.innerHTML = "";
        if ((state.page === 1 && !listEl.children.length)) statusEl.classList.remove('hidden');
        var params = new URLSearchParams();
        params.set('scope', window.MM.scope);
        params.set('tab', state.tab);
        params.set('page', state.page);
        if (state.query) params.set('q', state.query);
        return window.requestJson(window.MM.endpoints.feed + "?" + params.toString()).then(function(resp){
            state.loading = false;
            statusEl.classList.add('hidden');
            if (!resp.ok){
                window.toast(resp.message || "تعذّر تحميل الطلبات.", "error");
                return;
            }
            state.hasMore = !!resp.has_more;
            var items = resp.items || [];
            items.forEach(function(item){
                if (item && item.id) state.cache[item.id] = item;
                appendItemCard(item);
            });
            var empty = !listEl.children.length;
            emptyEl.classList.toggle('hidden', !empty);
            var txt = qs('#feedEmptyText');
            if (empty && txt){
                txt.textContent = state.query
                    ? "لا توجد نتائج مطابقة لكلمة البحث."
                    : (state.tab === "incoming" ? "لا توجد طلبات واردة حالياً." :
                       state.tab === "active"   ? "لا توجد طلبات نشطة حالياً." :
                                                   "لا توجد طلبات مكتملة حالياً.");
            }
        }).catch(function(){
            state.loading = false;
            statusEl.classList.add('hidden');
            window.toast("خطأ أثناء تحميل الطلبات.", "error");
        });
    }

    function appendItemCard(item){
        var listEl = qs('#feedList');
        var li = document.createElement('li');
        var meta = statusMeta(item.status);
        var targetKindIcon = item.target && item.target.kind === "branch" ? "fa-store" : "fa-car";
        var targetKindLabel = item.target && item.target.kind === "branch" ? "الفرع" : "السيارة";
        var targetLabel = item.target && item.target.label ? item.target.label : "—";
        var targetSub = item.target && item.target.subtitle ? item.target.subtitle : "";
        var region = item.target && item.target.region ? item.target.region : "";
        var client = item.client || {};
        var dept = item.target && item.target.department ? item.target.department : "";

        li.className = "rounded-2xl bg-white border border-slate-100 shadow-card overflow-hidden fade-in";
        li.innerHTML =
        '<article class="p-4">' +
          '<div class="flex items-start justify-between gap-3">' +
            '<div class="min-w-0 flex-1">' +
              '<div class="flex flex-wrap items-center gap-2">' +
                '<span class="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold border ' + meta.tone + '">' +
                  '<span class="h-2 w-2 rounded-full ' + meta.dot + '"></span>' +
                  '<span>' + meta.label + '</span>' +
                '</span>' +
                '<span class="text-[11px] text-muted inline-flex items-center gap-1">' +
                    '<i class="fa-regular fa-clock text-[10px]"></i>' + formatDate(item.created_at) +
                '</span>' +
              '</div>' +
              '<h3 class="mt-2 font-bold text-slate-900 line-clamp-2">' + (item.title || "طلب صيانة") + '</h3>' +
            '</div>' +
            '<div class="shrink-0 h-11 w-11 rounded-2xl bg-slate-50 border border-slate-100 text-brand inline-flex items-center justify-center">' +
                '<i class="fa-solid ' + targetKindIcon + '"></i>' +
            '</div>' +
          '</div>' +
          '<p class="mt-2 text-sm text-slate-600 line-clamp-3 leading-7">' + (item.description || "لا يوجد وصف.") + '</p>' +
          '<div class="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-2 text-[13px]">' +
            '<div class="rounded-xl bg-slate-50 border border-slate-100 px-3 py-2 min-w-0">' +
              '<div class="text-[11px] text-muted">' + targetKindLabel + '</div>' +
              '<div class="font-semibold text-slate-800 truncate">' + targetLabel + '</div>' +
              (targetSub ? '<div class="text-[11px] text-slate-500 truncate">'+targetSub+'</div>' : '') +
            '</div>' +
            '<div class="rounded-xl bg-slate-50 border border-slate-100 px-3 py-2 min-w-0">' +
              '<div class="text-[11px] text-muted">العميل / المسؤول</div>' +
              '<div class="font-semibold text-slate-800 truncate">' + (client.name || "—") + '</div>' +
              (client.phone ? '<a href="tel:' + client.phone + '" class="mt-0.5 text-[12px] text-brand inline-flex items-center gap-1 min-h-[24px]"><i class="fa-solid fa-phone"></i>' + client.phone + '</a>' : '') +
            '</div>' +
          '</div>' +
          '<div class="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-muted">' +
              (region ? '<span class="inline-flex items-center gap-1 rounded-full bg-white border border-slate-200 px-2.5 py-1"><i class="fa-solid fa-location-dot text-rose-500"></i>'+ region +'</span>' : '') +
              (dept ? '<span class="inline-flex items-center gap-1 rounded-full bg-white border border-slate-200 px-2.5 py-1"><i class="fa-solid fa-building text-brand"></i>'+ dept +'</span>' : '') +
              (item.odometer ? '<span class="inline-flex items-center gap-1 rounded-full bg-white border border-slate-200 px-2.5 py-1"><i class="fa-solid fa-gauge text-slate-500"></i>' + (Number(item.odometer).toLocaleString("en-US")) + ' كم</span>' : '') +
              (item.images && item.images.length ? '<span class="inline-flex items-center gap-1 rounded-full bg-white border border-slate-200 px-2.5 py-1"><i class="fa-solid fa-camera text-indigo-500"></i>' + item.images.length + ' صورة</span>' : '') +
              '<span class="inline-flex items-center gap-1 rounded-full bg-white border border-slate-200 px-2.5 py-1"><i class="fa-solid fa-calendar-day text-slate-500"></i>مدّة: ' + item.days_in_maintenance + ' يوم</span>' +
          '</div>' +
        '</article>' +
        '<div class="px-4 pb-4 flex items-stretch gap-2" data-feed-actions></div>';

        li.setAttribute('data-request-id', item.id);
        li.addEventListener('click', function(e){
            if (e.target.closest('[data-action]')) return;
            openDetail(item.id);
        });
        var actionsWrap = li.querySelector('[data-feed-actions]');
        renderQuickActions(actionsWrap, item, true);
        listEl.appendChild(li);
    }

    function renderQuickActions(container, item, compact){
        container.innerHTML = "";
        var primaryClass = compact
            ? "btn-touch flex-1 h-12 rounded-2xl text-sm font-semibold inline-flex items-center justify-center gap-1.5"
            : "btn-touch min-h-[56px] flex-1 rounded-2xl text-sm font-semibold inline-flex items-center justify-center gap-2";
        if (item.status === "new"){
            var approve = document.createElement('button');
            approve.setAttribute('data-action', 'approve');
            approve.className = primaryClass + " bg-emerald-600 hover:bg-emerald-700 active:bg-emerald-700 text-white";
            approve.innerHTML = '<i class="fa-solid fa-circle-check"></i><span>موافقة</span>';
            approve.addEventListener('click', function(ev){ ev.stopPropagation(); actionApprove(item.id); });

            var reject = document.createElement('button');
            reject.setAttribute('data-action', 'reject');
            reject.className = primaryClass + " bg-rose-600 hover:bg-rose-700 active:bg-rose-700 text-white";
            reject.innerHTML = '<i class="fa-solid fa-ban"></i><span>رفض</span>';
            reject.addEventListener('click', function(ev){ ev.stopPropagation(); openRejectModal(item); });

            container.appendChild(approve);
            container.appendChild(reject);
        } else if (item.status === "approved"){
            var start = document.createElement('button');
            start.setAttribute('data-action','start');
            start.className = primaryClass + " bg-brand hover:bg-brand-700 active:bg-brand-700 text-white";
            start.innerHTML = '<i class="fa-solid fa-play"></i><span>بدء التنفيذ</span>';
            start.addEventListener('click', function(ev){ ev.stopPropagation(); actionStart(item.id); });

            var reject = document.createElement('button');
            reject.setAttribute('data-action','reject');
            reject.className = primaryClass + " border border-slate-200 text-rose-600 bg-white hover:bg-rose-50 active:bg-rose-50";
            reject.innerHTML = '<i class="fa-solid fa-ban"></i><span>رفض</span>';
            reject.addEventListener('click', function(ev){ ev.stopPropagation(); openRejectModal(item); });

            container.appendChild(start);
            container.appendChild(reject);
        } else if (item.status === "in_progress"){
            var complete = document.createElement('button');
            complete.setAttribute('data-action','complete');
            complete.className = primaryClass + " bg-emerald-600 hover:bg-emerald-700 active:bg-emerald-700 text-white";
            complete.innerHTML = '<i class="fa-solid fa-check-double"></i><span>إكمال الصيانة</span>';
            complete.addEventListener('click', function(ev){ ev.stopPropagation(); openCompleteModal(item); });

            var details = document.createElement('button');
            details.setAttribute('data-action','details');
            details.className = primaryClass + " border border-slate-200 text-slate-700 bg-white hover:bg-slate-50 active:bg-slate-50";
            details.innerHTML = '<i class="fa-solid fa-eye"></i><span>التفاصيل</span>';
            details.addEventListener('click', function(ev){ ev.stopPropagation(); openDetail(item.id); });
            container.appendChild(complete);
            container.appendChild(details);
        } else {
            var reopen = document.createElement('button');
            reopen.setAttribute('data-action','reopen');
            reopen.className = primaryClass + " bg-brand hover:bg-brand-700 active:bg-brand-700 text-white";
            reopen.innerHTML = '<i class="fa-solid fa-rotate-right"></i><span>إعادة فتح</span>';
            reopen.addEventListener('click', function(ev){ ev.stopPropagation(); actionReopen(item.id); });

            var details = document.createElement('button');
            details.setAttribute('data-action','details');
            details.className = primaryClass + " border border-slate-200 text-slate-700 bg-white hover:bg-slate-50 active:bg-slate-50";
            details.innerHTML = '<i class="fa-solid fa-eye"></i><span>التفاصيل</span>';
            details.addEventListener('click', function(ev){ ev.stopPropagation(); openDetail(item.id); });
            container.appendChild(reopen);
            container.appendChild(details);
        }
    }

    function openDetail(id){
        var sheet = qs('#detailSheet');
        if (!sheet) return;
        sheet.classList.remove('hidden');
        sheet.classList.add('flex');
        if (isPendingId(id) && state.cache[id]){
            var cached = state.cache[id];
            qs('#detailTitle').textContent = cached.title || "طلب صيانة";
            renderDetail(cached);
            return Promise.resolve({ ok: true, item: cached });
        }
        var url = window.MM.endpoints.detail.replace('__ID__', id);
        qs('#detailTitle').textContent = "جاري تحميل التفاصيل…";
        return window.requestJson(url + "?scope=" + window.MM.scope).then(function(resp){
            if (!resp.ok){
                window.toast(resp.message || "تعذّر تحميل التفاصيل.", "error");
                closeDetail();
                return;
            }
            if (resp.item && resp.item.id) state.cache[resp.item.id] = resp.item;
            renderDetail(resp.item);
        });
    }

    function closeDetail(){
        var sheet = qs('#detailSheet');
        if (!sheet) return;
        sheet.classList.add('hidden');
        sheet.classList.remove('flex');
        state.detail = null;
    }

    function renderDetail(item){
        state.detail = item;
        var meta = statusMeta(item.status);
        var badge = qs('#detailStatusBadge');
        badge.className = "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold border " + meta.tone;
        badge.querySelector('span:first-child').className = "h-2 w-2 rounded-full " + meta.dot;
        qs('[data-detail-status]').textContent = meta.label;
        qs('#detailTitle').textContent = item.title || "طلب صيانة";

        var md = qs('#detailMeta');
        md.innerHTML = "";
        var items = [];
        items.push('<span class="inline-flex items-center gap-1"><i class="fa-regular fa-clock text-[10px]"></i>أنشئ في: ' + formatDate(item.created_at) + '</span>');
        if (item.approved_at) items.push('<span class="inline-flex items-center gap-1"><i class="fa-solid fa-circle-check text-[10px] text-emerald-500"></i>اعتمد في: ' + formatDate(item.approved_at) + '</span>');
        if (item.completed_at) items.push('<span class="inline-flex items-center gap-1"><i class="fa-solid fa-flag-checkered text-[10px] text-emerald-500"></i>أُكمل في: ' + formatDate(item.completed_at) + '</span>');
        items.push('<span class="inline-flex items-center gap-1"><i class="fa-solid fa-calendar-day text-[10px]"></i>مدّة الصيانة: ' + item.days_in_maintenance + ' يوم</span>');
        md.innerHTML = items.join('');

        var target = item.target || {};
        var isBranch = target.kind === "branch";
        var icon = qs('#detailTargetIcon');
        icon.className = "h-11 w-11 shrink-0 rounded-2xl bg-white border border-slate-200 flex items-center justify-center " + (isBranch ? "text-indigo-500" : "text-brand");
        icon.firstElementChild.className = "fa-solid " + (isBranch ? "fa-store text-lg" : "fa-car text-lg");
        qs('#detailTargetLabel').textContent = (isBranch ? "الفرع" : "السيارة") + (target.region ? " · " + target.region : "");
        qs('#detailTargetName').textContent = target.label || "—";
        var sub = [];
        if (target.subtitle) sub.push(target.subtitle);
        if (target.department) sub.push(target.department);
        if (item.odometer) sub.push("عداد: " + (Number(item.odometer).toLocaleString("en-US")) + " كم");
        qs('#detailTargetSub').innerHTML = sub.map(function(t){ return '<span>' + t + '</span>'; }).join('<span class="text-slate-300">·</span>');

        var client = item.client || {};
        qs('#detailClientName').textContent = client.name || "—";
        qs('#detailOdometer').textContent = (Number(item.odometer || 0).toLocaleString("en-US")) + " كم";

        var call = qs('#detailCallLink');
        if (client && client.phone){
            call.href = "tel:" + client.phone;
            call.classList.remove('pointer-events-none','opacity-50');
        } else {
            call.removeAttribute('href');
            call.classList.add('pointer-events-none','opacity-50');
        }
        var maps = qs('#detailMapsLink');
        var mapsUrl = window.buildMapsUrl(target);
        if (mapsUrl){
            maps.href = mapsUrl;
            maps.classList.remove('pointer-events-none','opacity-50');
        } else {
            maps.removeAttribute('href');
            maps.classList.add('pointer-events-none','opacity-50');
        }

        qs('#detailDescription').textContent = item.description || "لا يوجد وصف مفصّل.";

        var rejWrap = qs('#detailRejectionWrap');
        if (item.rejection_reason){
            rejWrap.classList.remove('hidden');
            qs('#detailRejectionReason').textContent = item.rejection_reason;
        } else {
            rejWrap.classList.add('hidden');
        }
        var compWrap = qs('#detailCompletionWrap');
        if (item.completion_comment){
            compWrap.classList.remove('hidden');
            qs('#detailCompletionComment').textContent = item.completion_comment;
        } else {
            compWrap.classList.add('hidden');
        }

        var imgWrap = qs('#detailImagesWrap');
        var images = qs('#detailImages');
        images.innerHTML = "";
        if (item.images && item.images.length){
            imgWrap.classList.remove('hidden');
            item.images.forEach(function(img){
                var a = document.createElement('a');
                a.href = img.url || "#";
                a.target = "_blank";
                a.rel = "noopener";
                a.className = "aspect-square rounded-2xl overflow-hidden border border-slate-100 bg-slate-50 inline-block";
                a.innerHTML = '<img src="' + (img.url || "") + '" alt="" loading="lazy" decoding="async" class="w-full h-full object-cover" />';
                images.appendChild(a);
            });
        } else {
            imgWrap.classList.add('hidden');
        }

        renderQuickActions(qs('#detailActions'), item, false);
    }

    function updateItemAfterAction(item){
        var badge = {
            incoming: 'incomingCount',
            active:   'activeCount',
            completed:'completedCount',
        };
        var counterType = function(status){
            if (status === 'new') return 'incoming';
            if (status === 'approved' || status === 'in_progress') return 'active';
            return 'completed';
        };
        var listEl = qs('#feedList');
        var currentTab = state.tab;

        var moved = item && item._moved_from_pending;
        var pendingSourceId = item && item._pending_source_id;
        var rejectedDone = item && item._pending_action_done === 'rejected';

        var oldStatus = 'new';
        if (state.detail){
            oldStatus = state.detail.status;
        } else if (moved || rejectedDone){
            oldStatus = 'new';
        } else {
            oldStatus = item.status;
        }
        var newStatus = item.status;
        var oldTab = counterType(oldStatus);
        var newTab = counterType(newStatus);

        if (moved || rejectedDone){
            oldTab = 'incoming';
            if (moved) newTab = counterType(newStatus);
        }

        if (oldTab !== newTab){
            window.MM[badge[oldTab]] = Math.max(0, window.MM[badge[oldTab]] - 1);
            window.MM[badge[newTab]] = (window.MM[badge[newTab]] || 0) + 1;
        } else if (rejectedDone){
            window.MM[badge[oldTab]] = Math.max(0, window.MM[badge[oldTab]] - 1);
        }
        updateBadgeCounts();

        // Remove the source pending card if present
        var removeIds = [];
        if (pendingSourceId) removeIds.push(pendingSourceId);
        if (rejectedDone) removeIds.push(item.id);

        removeIds.forEach(function(rid){
            var li = listEl.querySelector('[data-request-id="' + rid + '"]');
            if (li) listEl.removeChild(li);
        });

        // If action moved item to active tab (approve), insert it only if we are currently in active tab
        if (moved && currentTab === newTab){
            appendItemCard(item);
        } else if (!moved && !rejectedDone){
            var li = listEl.querySelector('[data-request-id="' + item.id + '"]');
            if (li){
                if (oldTab === newTab && oldTab === currentTab){
                    var next = li.nextSibling;
                    var parent = li.parentElement;
                    parent.removeChild(li);
                    appendItemCard(item);
                    var newLi = parent.querySelector('[data-request-id="' + item.id + '"]');
                    if (newLi && next) parent.insertBefore(newLi, next);
                } else if (oldTab === currentTab){
                    listEl.removeChild(li);
                }
            }
        }
        if (state.detail){
            var matchId = state.detail.id;
            if (pendingSourceId && matchId === pendingSourceId) matchId = item.id;
            if (state.detail.id === matchId){
                if (rejectedDone) closeDetail();
                else renderDetail(item);
            }
        }
    }

    function actionApprove(id){
        return action('approve', id, {}, "تمت الموافقة على الطلب بنجاح.");
    }
    function actionStart(id){
        return action('start', id, {}, "تم البدء بتنفيذ الطلب.");
    }
    function actionReopen(id){
        return action('reopen', id, {}, "تمت إعادة فتح الطلب.");
    }
    function isPendingId(id){
        return typeof id === 'string' && id.indexOf('pr-') === 0;
    }
    function extractPendingPk(id){
        return String(id).replace(/^pr-/, '');
    }
    function action(name, id, payload, successMsg){
        var url;
        var bodyPk = id;
        if (isPendingId(id)){
            var pk = extractPendingPk(id);
            url = window.MM.endpoints.pendingAction.replace('__ID__', pk).replace('__ACTION__', name);
            bodyPk = pk;
        } else {
            url = window.MM.endpoints.action.replace('__ID__', id).replace('__ACTION__', name);
        }
        return window.requestJson(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(Object.assign({ scope: window.MM.scope }, payload || {})),
        }).then(function(resp){
            if (!resp.ok){
                window.toast(resp.message || "تعذّر إجراء العملية.", "error");
                return resp;
            }
            window.toast(successMsg || "تمت العملية بنجاح.", "success");
            updateItemAfterAction(resp.item);
            return resp;
        });
    }

    function openRejectModal(item){
        state._pendingActionItem = item;
        var modal = qs('#rejectModal');
        qs('#rejectModalSubtitle').textContent = (item.title || "") + (item.target && item.target.label ? " · " + item.target.label : "");
        qs('#rejectReasonInput').value = "";
        qs('#rejectReasonError').classList.add('hidden');
        modal.classList.remove('hidden');
        setTimeout(function(){ qs('#rejectReasonInput').focus(); }, 50);
    }
    function closeRejectModal(){
        state._pendingActionItem = null;
        qs('#rejectModal').classList.add('hidden');
    }
    function submitReject(ev){
        if (ev) ev.preventDefault();
        var reason = (qs('#rejectReasonInput').value || "").trim();
        var item = state._pendingActionItem;
        if (!item) return false;
        qs('#rejectSubmitBtn').disabled = true;
        action('reject', item.id, { reason: reason }, "تم رفض الطلب بنجاح.").then(function(){
            qs('#rejectSubmitBtn').disabled = false;
            closeRejectModal();
        });
        return false;
    }

    function openCompleteModal(item){
        state._pendingCompleteItem = item;
        var modal = qs('#completeModal');
        qs('#completeModalSubtitle').textContent = (item.title || "") + (item.target && item.target.label ? " · " + item.target.label : "");
        qs('#completeCommentInput').value = item.completion_comment || "";
        modal.classList.remove('hidden');
    }
    function closeCompleteModal(){
        state._pendingCompleteItem = null;
        qs('#completeModal').classList.add('hidden');
    }
    function submitComplete(ev){
        if (ev) ev.preventDefault();
        var comment = (qs('#completeCommentInput').value || "").trim();
        var item = state._pendingCompleteItem;
        if (!item) return false;
        qs('#completeSubmitBtn').disabled = true;
        action('complete', item.id, { comment: comment }, "تم تأكيد إكمال الصيانة بنجاح.").then(function(){
            qs('#completeSubmitBtn').disabled = false;
            closeCompleteModal();
        });
        return false;
    }

    function bindEvents(){
        qsa('[data-tab-btn]').forEach(function(btn){
            btn.addEventListener('click', function(){
                setTab(btn.getAttribute('data-tab-btn'));
            });
        });
        var counters = qsa('[data-counter-role]');
        counters.forEach(function(el){
            var role = el.getAttribute('data-counter-role');
            if (role === 'counterIncoming') el.addEventListener('click', function(){ setTab('incoming'); });
            if (role === 'counterActive')   el.addEventListener('click', function(){ setTab('active'); });
            if (role === 'counterCompleted')el.addEventListener('click', function(){ setTab('completed'); });
            if (el.tagName.toLowerCase() === 'a') el.addEventListener('click', function(e){ e.preventDefault(); });
        });
        var input = qs('#feedSearch');
        var debounce = null;
        input.addEventListener('input', function(){
            clearTimeout(debounce);
            var val = (input.value || "").trim();
            debounce = setTimeout(function(){
                state.query = val;
                state.page = 1;
                state.hasMore = true;
                qs('#feedList').innerHTML = "";
                loadFeed(true);
            }, 320);
        });
        var sheet = qs('#detailSheet');
        sheet.querySelector('[data-detail-close]').addEventListener('click', closeDetail);
        sheet.querySelector('[data-detail-overlay]').addEventListener('click', closeDetail);

        var rej = qs('#rejectModal');
        rej.querySelector('[data-reject-close]').addEventListener('click', closeRejectModal);
        rej.querySelector('[data-reject-overlay]').addEventListener('click', closeRejectModal);
        qs('#rejectForm').addEventListener('submit', submitReject);

        var cmp = qs('#completeModal');
        cmp.querySelector('[data-complete-close]').addEventListener('click', closeCompleteModal);
        cmp.querySelector('[data-complete-overlay]').addEventListener('click', closeCompleteModal);
        qs('#completeForm').addEventListener('submit', submitComplete);

        window.addEventListener('hashchange', function(){
            var t = getInitialTab();
            if (t !== state.tab) setTab(t);
        });
        document.addEventListener('keydown', function(e){
            if (e.key === "Escape"){
                if (!qs('#rejectModal').classList.contains('hidden')) return closeRejectModal();
                if (!qs('#completeModal').classList.contains('hidden')) return closeCompleteModal();
                if (!qs('#detailSheet').classList.contains('hidden')) return closeDetail();
            }
        });

        // Infinite scroll
        var io;
        if ('IntersectionObserver' in window){
            io = new IntersectionObserver(function(entries){
                entries.forEach(function(en){
                    if (en.isIntersecting && state.hasMore && !state.loading){
                        state.page = state.page + 1;
                        loadFeed(false);
                    }
                });
            }, { rootMargin: "400px 0px" });
            var sentinel = qs('#feedSentinel');
            if (sentinel) io.observe(sentinel);
        } else {
            qs('#feed').addEventListener('scroll', function(){
                var el = qs('#feed');
                if (el.scrollTop + el.clientHeight + 320 >= el.scrollHeight && state.hasMore && !state.loading){
                    state.page += 1;
                    loadFeed(false);
                }
            });
        }
    }

    var pollingTimer = null;
    function startRealtimeSync(){
        stopRealtimeSync();
        pollingTimer = setInterval(function(){
            try {
                var params = new URLSearchParams();
                params.set('scope', window.MM.scope);
                params.set('tab', state.tab);
                params.set('page', '1');
                params.set('counts_only', '1');
                fetch(window.MM.endpoints.feed + "?" + params.toString(), {
                    method: 'GET',
                    credentials: 'same-origin',
                    headers: { 'X-Requested-With': 'XMLHttpRequest' },
                }).then(function(r){ if (!r.ok) throw new Error(); return r.json(); })
                .then(function(resp){
                    if (!resp.ok) return;
                    var ic = typeof resp.incoming_count === 'number' ? resp.incoming_count : null;
                    var ac = typeof resp.active_count === 'number' ? resp.active_count : null;
                    var cc = typeof resp.completed_count === 'number' ? resp.completed_count : null;
                    var changed = false;
                    if (ic !== null && ic !== window.MM.incomingCount){ window.MM.incomingCount = ic; changed = true; }
                    if (ac !== null && ac !== window.MM.activeCount){ window.MM.activeCount = ac; changed = true; }
                    if (cc !== null && cc !== window.MM.completedCount){ window.MM.completedCount = cc; changed = true; }
                    if (changed) updateBadgeCounts();
                    // If we are on page 1, also sync visible feed items (add new / remove stale) when tab counts diverge
                    if (state.page === 1 && changed) {
                        loadFeed(false);
                    }
                }).catch(function(){});
            } catch(e){}
        }, 5000);
    }
    function stopRealtimeSync(){
        if (pollingTimer){ clearInterval(pollingTimer); pollingTimer = null; }
    }

    function init(){
        updateBadgeCounts();
        // Set initial active tab style
        qsa('[data-tab-btn]').forEach(function(btn){
            var active = btn.getAttribute('data-tab-btn') === state.tab;
            btn.classList.toggle('!text-slate-900', active);
            btn.classList.toggle('!text-slate-500', !active);
            btn.classList.toggle('bg-slate-100', active);
        });
        bindEvents();
        loadFeed(true);
        startRealtimeSync();
        document.addEventListener('visibilitychange', function(){
            if (document.hidden){ stopRealtimeSync(); }
            else { startRealtimeSync(); loadFeed(false); }
        });
    }

    if (document.readyState === 'loading'){
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
