import json
import os
from collections import deque

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q, Count
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from .models import MaintenanceRequest, MaintenanceActionAudit, MaintenanceImage
from pending_requests.models import PendingMaintenanceReport, RequestLog
from pending_requests.utils import send_request_status_notification
from accounts.permissions import (
    CENTRAL_MAINT_SCOPE_GROUP,
    BRANCH_MAINT_SCOPE_GROUP,
    has_central_maintenance_access,
    has_branch_maintenance_access,
    is_central_only_scope,
    is_branch_only_scope,
)

User = get_user_model()

PAGE_SIZE = 15


def _absolute_media_url(file_field_or_path):
    """Given either a FieldFile, ImageFieldFile, or a raw path string, return a
    URL that starts with MEDIA_URL so browsers resolve it against the site
    root (not relative to the current page path like /maintenance/mobile/...).
    """
    if not file_field_or_path:
        return ""
    raw_path = ""
    if hasattr(file_field_or_path, "url"):
        raw_path = file_field_or_path.url
    elif isinstance(file_field_or_path, str):
        raw_path = file_field_or_path
    else:
        raw_path = str(file_field_or_path)
    if not raw_path:
        return ""
    media_url = getattr(settings, "MEDIA_URL", "/media/")
    if raw_path.startswith("http://") or raw_path.startswith("https://") or raw_path.startswith("//"):
        return raw_path
    if raw_path.startswith(media_url):
        return raw_path
    if raw_path.startswith("/"):
        raw_without_leading = raw_path.lstrip("/")
        media_without_leading = media_url.lstrip("/")
        if raw_without_leading.startswith(media_without_leading):
            return "/" + raw_without_leading
    return media_url.rstrip("/") + "/" + raw_path.lstrip("/")


def _is_central_maintenance_admin(user):
    """Back-compat wrapper that returns True for system admins OR users
    explicitly allowed to access central maintenance."""
    return has_central_maintenance_access(user)


def _get_branch_ids_for_user(user):
    if not user.is_authenticated:
        return set()
    profile = getattr(user, "employee_profile", None)
    if profile:
        if profile.managed_branches.exists():
            return set(profile.managed_branches.values_list("id", flat=True))
        if profile.department:
            from fleet.models import Branch
            return set(
                Branch.objects.filter(is_active=True, department=profile.department).values_list("id", flat=True)
            )
    return set()


def _is_branch_maintenance_admin(user):
    """Back-compat wrapper. Branch-only scoped users also count here if
    they have the Branch Maintenance Manager group. Admins and central
    maintenance users also can view branch pages."""
    if not user.is_authenticated:
        return False
    if has_branch_maintenance_access(user):
        return True
    if is_branch_only_scope(user):
        return bool(_get_branch_ids_for_user(user))
    return False


def _serialize_request(req):
    target = None
    if req.car_id:
        car = req.car
        driver_assignment = None
        if car_id := car.pk:
            from fleet.models import CarAssignment
            driver_assignment = (
                CarAssignment.objects.filter(car_id=car_id, end_date__isnull=True)
                .select_related("driver", "driver__user", "car__region")
                .order_by("-start_date")
                .first()
            )
        driver = driver_assignment.driver if driver_assignment else None
        driver_name = ""
        driver_phone = ""
        if driver:
            if driver.user:
                driver_name = driver.user.get_full_name() or driver.user.username
            if not driver_name:
                driver_name = f"{driver.first_name} {driver.last_name}".strip()
            driver_phone = getattr(driver, "phone", "") or ""
        region_name = ""
        if driver_assignment and driver_assignment.region:
            region_name = driver_assignment.region.name
        elif car.region:
            region_name = car.region.name
        target = {
            "kind": "car",
            "id": car.pk,
            "label": car.plate_number or "-",
            "subtitle": f"{car.brand or ''} {car.year or ''}".strip() or "-",
            "department": (car.department.name_ar if car.department else "") or "",
            "region": region_name or "",
            "address": "",
            "phone": "",
            "lat": "",
            "lng": "",
            "plate_number": car.plate_number or "",
            "vin": car.vin or "",
        }
        client = {
            "name": driver_name or ("-" if driver else "-"),
            "phone": driver_phone or "",
        }
    elif req.branch_id:
        branch = req.branch
        target = {
            "kind": "branch",
            "id": branch.pk,
            "label": (branch.legal_name or branch.name) or "-",
            "subtitle": branch.name or "",
            "department": (branch.department.name_ar if branch.department else "") or "",
            "region": (branch.region.name if branch.region else "") or "",
            "address": (branch.address or "") or "",
            "phone": (branch.contact_phone or "") or "",
            "lat": "",
            "lng": "",
        }
        client = {
            "name": (branch.manager.__str__() if branch.manager else "") or target["label"],
            "phone": target["phone"],
        }
    else:
        target = {"kind": "unknown"}
        client = {"name": "", "phone": ""}

    created_by = req.created_by
    if created_by and not client["name"]:
        client["name"] = created_by.get_full_name() or created_by.username

    images = []
    for img_obj in req.images.order_by("created_at").all():
        images.append({
            "id": img_obj.pk,
            "caption": img_obj.caption or "",
            "url": _absolute_media_url(img_obj.image),
        })

    result = {
        "id": req.pk,
        "title": req.title or "",
        "description": req.description or "",
        "odometer": int(req.odometer or 0),
        "status": req.status,
        "created_at": timezone.localtime(req.created_at).isoformat() if req.created_at else None,
        "updated_at": timezone.localtime(req.updated_at).isoformat() if req.updated_at else None,
        "completed_at": timezone.localtime(req.completed_at).isoformat() if getattr(req, "completed_at", None) else None,
        "approved_at": timezone.localtime(req.approved_at).isoformat() if req.approved_at else None,
        "rejected_at": timezone.localtime(req.rejected_at).isoformat() if getattr(req, "rejected_at", None) else None,
        "completion_comment": getattr(req, "completion_comment", "") or "",
        "rejection_reason": req.rejection_reason or "",
        "days_in_maintenance": req.get_days_in_maintenance() if hasattr(req, "get_days_in_maintenance") else 0,
        "target": target,
        "client": client,
        "images": images,
        "created_by": (created_by.get_full_name() or created_by.username) if created_by else "",
    }
    if getattr(req, "is_pending_report", False):
        result["id"] = req.serial_id
        result["is_pending_report"] = True
        result["pending_pk"] = req.pk
        result["status"] = "new"  # treat pending report as new/incoming
    return result


def _serialize_pending_report(pr):
    """Convert a PendingMaintenanceReport into the same flat shape used by
    MaintenanceRequest (mobile feed cards + detail sheet) so the frontend
    can render both sources uniformly.
    """
    # Build a lightweight wrapper that carries a few attributes the generic
    # serializer expects, without losing access to the real report instance.
    submitted_at_local = timezone.localtime(pr.submitted_at) if pr.submitted_at else None
    target = None
    client = {"name": pr.submitter_name or "", "phone": pr.submitter_contact or ""}

    if pr.car_id and pr.car:
        car = pr.car
        driver_assignment = None
        from fleet.models import CarAssignment
        driver_assignment = (
            CarAssignment.objects.filter(car_id=car.pk, end_date__isnull=True)
            .select_related("driver", "driver__user", "car__region")
            .order_by("-start_date")
            .first()
        )
        driver = driver_assignment.driver if driver_assignment else None
        driver_name = ""
        driver_phone = ""
        if driver:
            if driver.user:
                driver_name = driver.user.get_full_name() or driver.user.username
            if not driver_name:
                driver_name = f"{driver.first_name} {driver.last_name}".strip()
            driver_phone = getattr(driver, "phone", "") or ""
        if not client["name"]:
            client["name"] = driver_name
        if not client["phone"]:
            client["phone"] = driver_phone
        region_name = ""
        if driver_assignment and driver_assignment.region:
            region_name = driver_assignment.region.name
        elif car.region:
            region_name = car.region.name
        target = {
            "kind": "car",
            "id": car.pk,
            "label": car.plate_number or "-",
            "subtitle": f"{car.brand or ''} {car.year or ''}".strip() or "-",
            "department": (car.department.name_ar if car.department else "") or "",
            "region": region_name or "",
            "address": pr.submitter_address or "",
            "phone": "",
            "lat": "",
            "lng": "",
            "plate_number": car.plate_number or "",
            "vin": car.vin or "",
        }
    elif pr.branch_id and pr.branch:
        branch = pr.branch
        target = {
            "kind": "branch",
            "id": branch.pk,
            "label": (branch.legal_name or branch.name) or "-",
            "subtitle": branch.name or "",
            "department": (branch.department.name_ar if branch.department else "") or "",
            "region": (branch.region.name if branch.region else "") or "",
            "address": (branch.address or pr.submitter_address) or "",
            "phone": (branch.contact_phone or pr.submitter_contact) or "",
            "lat": "",
            "lng": "",
        }
        if not client["name"]:
            client["name"] = (branch.manager.__str__() if branch.manager else "") or target["label"]
        if not client["phone"]:
            client["phone"] = target["phone"]
    else:
        target = {"kind": "unknown"}

    images = []
    seen_urls = set()
    # Multi-image gallery first, then legacy single image field as fallback.
    for pending_img in pr.images.order_by("created_at").all():
        if not pending_img.image:
            continue
        url = _absolute_media_url(pending_img.image)
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        images.append({"id": pending_img.pk, "caption": "", "url": url})
    if not images and pr.image:
        url = _absolute_media_url(pr.image)
        if url:
            images.append({"id": 0, "caption": "", "url": url})

    title = (pr.title or "").strip() or f"طلب صيانة من QR - {pr.target_display or ''}"
    # Pending reports are rendered as if "new/incoming" so they appear inside
    # the same tabs/counters as the real MaintenanceRequest rows. We use an
    # artificial primary key to keep rows clearly distinguishable from
    # real database rows in the feed while still rendering identically.
    return {
        "id": f"pr-{pr.pk}",
        "pending_pk": pr.pk,
        "is_pending_report": True,
        "title": title,
        "description": pr.description or "",
        "odometer": int(pr.car.current_mileage or 0) if pr.car_id and pr.car else 0,
        "status": "new",
        "created_at": submitted_at_local.isoformat() if submitted_at_local else None,
        "updated_at": submitted_at_local.isoformat() if submitted_at_local else None,
        "completed_at": None,
        "approved_at": timezone.localtime(pr.approved_at).isoformat() if pr.approved_at else None,
        "rejected_at": timezone.localtime(pr.rejected_at).isoformat() if pr.rejected_at else None,
        "completion_comment": "",
        "rejection_reason": pr.rejection_reason or "",
        "days_in_maintenance": 0,
        "target": target,
        "client": client,
        "images": images,
        "created_by": (pr.submitter_name or "طلب QR"),
    }


def _build_pending_qs(user, *, scope):
    """Filter PendingMaintenanceReport rows that a given mobile user is
    allowed to see. Only status='pending' rows are merged into the
    incoming feed (approved/rejected ones live in the regular pending list).
    """
    if scope == "central":
        if not _is_central_maintenance_admin(user):
            return PendingMaintenanceReport.objects.none()
        qs = PendingMaintenanceReport.objects.filter(car__isnull=False, status="pending")
    else:
        if _is_central_maintenance_admin(user):
            qs = PendingMaintenanceReport.objects.filter(branch__isnull=False, status="pending")
        else:
            if not _is_branch_maintenance_admin(user):
                return PendingMaintenanceReport.objects.none()
            branch_ids = _get_branch_ids_for_user(user)
            if not branch_ids:
                return PendingMaintenanceReport.objects.none()
            qs = PendingMaintenanceReport.objects.filter(
                branch_id__in=branch_ids, status="pending"
            )
    return qs.select_related("car", "branch", "car__region", "branch__region", "branch__department").prefetch_related("images")


def _build_base_queryset(user, *, scope):
    if scope == "central":
        if not _is_central_maintenance_admin(user):
            return MaintenanceRequest.objects.none()
        # Central mobile page is dedicated to CAR maintenance requests only.
        qs = MaintenanceRequest.objects.filter(car__isnull=False)
    else:
        if _is_central_maintenance_admin(user):
            # Central admin landing on branch mobile page: show ALL branch
            # maintenance requests (any branch), not car-only ones.
            qs = MaintenanceRequest.objects.filter(branch__isnull=False)
        else:
            if not _is_branch_maintenance_admin(user):
                return MaintenanceRequest.objects.none()
            branch_ids = _get_branch_ids_for_user(user)
            if not branch_ids:
                return MaintenanceRequest.objects.none()
            # Branch-scoped users: only requests explicitly attached to their
            # managed branches.
            qs = MaintenanceRequest.objects.filter(branch_id__in=branch_ids)
    return (
        qs.select_related(
            "car",
            "car__region",
            "car__department",
            "branch",
            "branch__region",
            "branch__department",
            "branch__manager",
            "branch__manager__user",
            "created_by",
        )
        .prefetch_related("images")
        .order_by("-created_at")
    )


def _get_status_filter(tab):
    if tab == "incoming":
        return ["new"]
    if tab == "active":
        return ["approved", "in_progress"]
    if tab == "completed":
        return ["completed", "rejected"]
    return None


class CentralMaintenanceMobileView(LoginRequiredMixin, TemplateView):
    template_name = "maintenance/mobile_central.html"

    def dispatch(self, request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return self.handle_no_permission()
        if is_branch_only_scope(user):
            return HttpResponseForbidden(
                "Access denied: your account is restricted to branch maintenance only."
            )
        if not (has_central_maintenance_access(user) or is_system_admin_backcompat(user)):
            return HttpResponseForbidden("Access denied: you don't have central maintenance permissions.")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["user_name"] = (
            self.request.user.get_full_name() or self.request.user.username
        )
        ctx["user_name_json"] = json.dumps(ctx["user_name"], ensure_ascii=False)
        ctx["scope"] = "central"
        base_qs = _build_base_queryset(self.request.user, scope="central")
        pending_qs = _build_pending_qs(self.request.user, scope="central")
        summary = base_qs.aggregate(
            incoming=Count("id", filter=Q(status="new")),
            active=Count("id", filter=Q(status__in=["approved", "in_progress"])),
            completed=Count("id", filter=Q(status__in=["completed", "rejected"])),
        )
        ctx["incoming_count"] = int(summary["incoming"] or 0) + pending_qs.count()
        ctx["active_count"] = int(summary["active"] or 0)
        ctx["completed_count"] = int(summary["completed"] or 0)
        return ctx


class BranchMaintenanceMobileView(LoginRequiredMixin, TemplateView):
    template_name = "maintenance/mobile_branch.html"

    def dispatch(self, request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return self.handle_no_permission()
        if is_central_only_scope(user):
            return HttpResponseForbidden(
                "Access denied: your account is restricted to central maintenance only."
            )
        if not (has_branch_maintenance_access(user) or is_system_admin_backcompat(user)):
            return HttpResponseForbidden("Access denied: you don't have branch maintenance permissions.")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["user_name"] = (
            self.request.user.get_full_name() or self.request.user.username
        )
        ctx["user_name_json"] = json.dumps(ctx["user_name"], ensure_ascii=False)
        ctx["scope"] = "branch"
        base_qs = _build_base_queryset(self.request.user, scope="branch")
        pending_qs = _build_pending_qs(self.request.user, scope="branch")
        summary = base_qs.aggregate(
            incoming=Count("id", filter=Q(status="new")),
            active=Count("id", filter=Q(status__in=["approved", "in_progress"])),
            completed=Count("id", filter=Q(status__in=["completed", "rejected"])),
        )
        ctx["incoming_count"] = int(summary["incoming"] or 0) + pending_qs.count()
        ctx["active_count"] = int(summary["active"] or 0)
        ctx["completed_count"] = int(summary["completed"] or 0)
        return ctx


def is_system_admin_backcompat(user):
    if not user or not user.is_authenticated:
        return False
    return bool(getattr(user, "is_superuser", False) or getattr(user, "is_staff", False))


class MaintenanceRequestsFeedAPI(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        try:
            page = max(1, int(request.GET.get("page", "1")))
        except ValueError:
            page = 1
        scope = (request.GET.get("scope") or "").strip() or "central"
        if scope not in {"central", "branch"}:
            return JsonResponse({"ok": False, "message": "Invalid scope."}, status=400)
        user = request.user
        if scope == "central" and is_branch_only_scope(user):
            return JsonResponse({"ok": False, "message": "Access denied."}, status=403)
        if scope == "branch" and is_central_only_scope(user):
            return JsonResponse({"ok": False, "message": "Access denied."}, status=403)
        tab = (request.GET.get("tab") or "incoming").strip()
        if tab not in {"incoming", "active", "completed"}:
            tab = "incoming"
        q = (request.GET.get("q") or "").strip()

        qs = _build_base_queryset(request.user, scope=scope)
        pending_qs = _build_pending_qs(request.user, scope=scope)
        base_qs_all = _build_base_queryset(request.user, scope=scope)
        pending_qs_all = _build_pending_qs(request.user, scope=scope)

        incoming_count = (
            base_qs_all.filter(status__in=_get_status_filter("incoming")).count() + pending_qs_all.count()
        )
        active_count = base_qs_all.filter(status__in=_get_status_filter("active")).count()
        completed_count = base_qs_all.filter(status__in=_get_status_filter("completed")).count()

        statuses = _get_status_filter(tab)
        if statuses:
            qs = qs.filter(status__in=statuses)

        if q:
            if scope == "central":
                qs = qs.filter(
                    Q(title__icontains=q)
                    | Q(description__icontains=q)
                    | Q(car__plate_number__icontains=q)
                )
                pending_qs = pending_qs.filter(
                    Q(title__icontains=q)
                    | Q(description__icontains=q)
                    | Q(car__plate_number__icontains=q)
                )
            else:
                qs = qs.filter(
                    Q(title__icontains=q)
                    | Q(description__icontains=q)
                    | Q(branch__name__icontains=q)
                    | Q(branch__legal_name__icontains=q)
                )
                pending_qs = pending_qs.filter(
                    Q(title__icontains=q)
                    | Q(description__icontains=q)
                    | Q(branch__name__icontains=q)
                    | Q(branch__legal_name__icontains=q)
                )

        if tab != "incoming":
            # Active and completed tabs do not include pending reports (not yet real maintenance work).
            start = (page - 1) * PAGE_SIZE
            end = start + PAGE_SIZE + 1
            rows = list(qs[start:end])
            has_more = len(rows) > PAGE_SIZE
            if has_more:
                rows = rows[:PAGE_SIZE]
            data = [_serialize_request(r) for r in rows]
            return JsonResponse({
                "ok": True,
                "page": page,
                "has_more": has_more,
                "count": len(data),
                "items": data,
                "incoming_count": incoming_count,
                "active_count": active_count,
                "completed_count": completed_count,
            })

        # Incoming tab = merge PendingMaintenanceReport rows + real MaintenanceRequest rows,
        # then sort chronologically newest first, then apply pagination over the merged list.
        pending_limit = page * PAGE_SIZE
        real_limit = page * PAGE_SIZE
        pending_batch = [_serialize_pending_report(x) for x in list(pending_qs[:pending_limit])]
        real_batch = [_serialize_request(x) for x in list(qs[:real_limit])]
        merged = sorted(
            pending_batch + real_batch,
            key=lambda d: (d.get("created_at") or ""),
            reverse=True,
        )
        start_idx = (page - 1) * PAGE_SIZE
        end_idx = start_idx + PAGE_SIZE + 1
        paged = merged[start_idx:end_idx]
        has_more = len(paged) > PAGE_SIZE
        if has_more:
            paged = paged[:PAGE_SIZE]
        return JsonResponse({
            "ok": True,
            "page": page,
            "has_more": has_more,
            "count": len(paged),
            "items": paged,
            "incoming_count": incoming_count,
            "active_count": active_count,
            "completed_count": completed_count,
        })


class MaintenanceRequestDetailAPI(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        scope = (request.GET.get("scope") or "").strip() or "central"
        if scope not in {"central", "branch"}:
            return JsonResponse({"ok": False, "message": "Invalid scope."}, status=400)
        user = request.user
        if scope == "central" and is_branch_only_scope(user):
            return JsonResponse({"ok": False, "message": "Access denied."}, status=403)
        if scope == "branch" and is_central_only_scope(user):
            return JsonResponse({"ok": False, "message": "Access denied."}, status=403)
        pk = int(kwargs["pk"])
        base_qs = _build_base_queryset(request.user, scope=scope)
        req = get_object_or_404(base_qs, pk=pk)
        return JsonResponse({"ok": True, "item": _serialize_request(req)})


class MaintenanceActionAPI(LoginRequiredMixin, View):
    def _get_scope(self, data):
        scope = (data.get("scope") or "").strip() or "central"
        return scope if scope in {"central", "branch"} else None

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        action = kwargs["action"]
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            payload = {}
        scope = self._get_scope(payload)
        if not scope:
            return JsonResponse({"ok": False, "message": "Invalid scope."}, status=400)
        user = request.user
        if scope == "central" and is_branch_only_scope(user):
            return JsonResponse({"ok": False, "message": "Access denied."}, status=403)
        if scope == "branch" and is_central_only_scope(user):
            return JsonResponse({"ok": False, "message": "Access denied."}, status=403)
        pk = kwargs["pk"]
        base_qs = _build_base_queryset(request.user, scope=scope)
        req = get_object_or_404(base_qs, pk=pk)
        now = timezone.now()
        prev_status = req.status
        notes = ""
        if action == "approve":
            if req.status not in {"new", "rejected"}:
                return JsonResponse(
                    {"ok": False, "message": "لا يمكن الموافقة على هذا الطلب في حالته الحالية."},
                    status=400,
                )
            req.status = "in_progress"
            req.approved_by = request.user
            req.approved_at = now
            req.rejection_reason = ""
            req.rejected_by = None
            req.rejected_at = None
            if req.car_id and req.car:
                if req.car.status not in {"maintenance", "inactive"}:
                    if not req.previous_car_status:
                        req.previous_car_status = req.car.status
                    req.car.status = "maintenance"
                    req.car.save(update_fields=["status"])
            req.save()
            MaintenanceActionAudit.objects.create(
                request=req,
                action="approve",
                performed_by=request.user,
                performed_at=now,
                previous_status=prev_status,
                new_status=req.status,
            )
            if req.pending_maintenance_report_id:
                pending = req.pending_maintenance_report
                pending.status = "approved"
                pending.approved_by = request.user
                pending.approved_at = now
                pending.save(update_fields=["status", "approved_by", "approved_at"])
            return JsonResponse({"ok": True, "item": _serialize_request(req)})

        if action == "reject":
            if req.status not in {"new", "approved", "in_progress"}:
                return JsonResponse(
                    {"ok": False, "message": "لا يمكن رفض هذا الطلب في حالته الحالية."},
                    status=400,
                )
            reason = (payload.get("reason") or "").strip()
            req.status = "rejected"
            req.rejection_reason = reason
            req.rejected_by = request.user
            req.rejected_at = now
            if req.car_id and req.car and req.car.status == "maintenance":
                other_open = req.car.maintenance_requests.exclude(pk=req.pk).exclude(status__in=["completed", "rejected"]).exists()
                if not other_open:
                    prev = req.previous_car_status or "available"
                    if prev == "assigned" and not req.car.assignments.filter(end_date__isnull=True).exists():
                        prev = "available"
                    req.car.status = prev
                    req.car.save(update_fields=["status"])
            req.save()
            MaintenanceActionAudit.objects.create(
                request=req,
                action="reject",
                performed_by=request.user,
                performed_at=now,
                previous_status=prev_status,
                new_status=req.status,
                notes=reason,
            )
            if req.pending_maintenance_report_id:
                pending = req.pending_maintenance_report
                pending.status = "rejected"
                pending.rejection_reason = reason
                pending.rejected_by = request.user
                pending.rejected_at = now
                pending.save(update_fields=["status", "rejection_reason", "rejected_by", "rejected_at"])
            return JsonResponse({"ok": True, "item": _serialize_request(req)})

        if action == "complete":
            if req.status not in {"approved", "in_progress"}:
                return JsonResponse(
                    {"ok": False, "message": "لا يمكن إكمال الطلب في حالته الحالية."},
                    status=400,
                )
            comment = (payload.get("comment") or "").strip()
            req.completion_comment = comment
            req.status = "completed"
            req.completed_at = now
            req.save()
            if req.car_id and req.car:
                other_open = req.car.maintenance_requests.exclude(pk=req.pk).exclude(status__in=["completed", "rejected"]).exists()
                if not other_open and req.car.status == "maintenance":
                    prev = req.previous_car_status or "available"
                    if prev == "assigned" and not req.car.assignments.filter(end_date__isnull=True).exists():
                        prev = "available"
                    req.car.status = prev
                    req.car.save(update_fields=["status"])
            MaintenanceActionAudit.objects.create(
                request=req,
                action="complete",
                performed_by=request.user,
                performed_at=now,
                previous_status=prev_status,
                new_status=req.status,
                notes=comment,
            )
            return JsonResponse({"ok": True, "item": _serialize_request(req)})

        if action == "start":
            if req.status != "approved":
                return JsonResponse(
                    {"ok": False, "message": "لا يمكن البدء بتنفيذ الطلب في حالته الحالية."},
                    status=400,
                )
            req.status = "in_progress"
            req.save()
            MaintenanceActionAudit.objects.create(
                request=req,
                action="start",
                performed_by=request.user,
                performed_at=now,
                previous_status=prev_status,
                new_status=req.status,
            )
            return JsonResponse({"ok": True, "item": _serialize_request(req)})

        if action == "reopen":
            if req.status not in {"completed", "rejected"}:
                return JsonResponse(
                    {"ok": False, "message": "لا يمكن إعادة فتح الطلب في حالته الحالية."},
                    status=400,
                )
            req.status = "in_progress"
            req.completed_at = None
            req.completion_comment = ""
            req.rejection_reason = ""
            req.rejected_by = None
            req.rejected_at = None
            req.save()
            if req.car_id and req.car:
                if req.car.status not in {"maintenance", "inactive"}:
                    if not req.previous_car_status:
                        req.previous_car_status = req.car.status
                    req.car.status = "maintenance"
                    req.car.save(update_fields=["status"])
            MaintenanceActionAudit.objects.create(
                request=req,
                action="reopen",
                performed_by=request.user,
                performed_at=now,
                previous_status=prev_status,
                new_status=req.status,
            )
            return JsonResponse({"ok": True, "item": _serialize_request(req)})

        return JsonResponse({"ok": False, "message": "إجراء غير معروف."}, status=400)


class PendingMaintenanceActionAPI(LoginRequiredMixin, View):
    def _get_scope(self, data):
        scope = (data.get("scope") or "").strip() or "central"
        return scope if scope in {"central", "branch"} else None

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        action = kwargs["action"]
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            payload = {}
        scope = self._get_scope(payload)
        if not scope:
            return JsonResponse({"ok": False, "message": "Invalid scope."}, status=400)
        user = request.user
        if scope == "central" and is_branch_only_scope(user):
            return JsonResponse({"ok": False, "message": "Access denied."}, status=403)
        if scope == "branch" and is_central_only_scope(user):
            return JsonResponse({"ok": False, "message": "Access denied."}, status=403)
        try:
            pending_pk = int(kwargs["pk"])
        except (TypeError, ValueError):
            return JsonResponse({"ok": False, "message": "Invalid pending pk."}, status=400)
        pending_qs = _build_pending_qs(request.user, scope=scope)
        pending = get_object_or_404(pending_qs, pk=pending_pk, status="pending")
        now = timezone.now()

        if action == "approve":
            if pending.car_id and pending.car:
                maintenance_request = MaintenanceRequest.objects.create(
                    car=pending.car,
                    branch=None,
                    title=(pending.title or f"QR Maintenance Request - {pending.car.plate_number}"),
                    description=pending.description,
                    created_by=request.user,
                    status="in_progress",
                    approved_by=request.user,
                    approved_at=now,
                    odometer=pending.car.current_mileage or 0,
                    pending_maintenance_report=pending,
                )
                if pending.car.status not in {"maintenance", "inactive"}:
                    maintenance_request.previous_car_status = pending.car.status
                    pending.car.status = "maintenance"
                    pending.car.save(update_fields=["status"])
            else:
                maintenance_request = MaintenanceRequest.objects.create(
                    car=None,
                    branch=pending.branch,
                    title=(pending.title or f"QR Maintenance Request - {pending.target_display}"),
                    description=pending.description,
                    created_by=request.user,
                    status="in_progress",
                    approved_by=request.user,
                    approved_at=now,
                    odometer=0,
                    pending_maintenance_report=pending,
                )

            sources = []
            seen_names = set()
            pending_images = list(pending.images.all())
            if pending_images:
                for pimg in pending_images:
                    if not pimg.image:
                        continue
                    name = getattr(pimg.image, "name", "") or ""
                    if name and name in seen_names:
                        continue
                    if name:
                        seen_names.add(name)
                    sources.append(pimg.image)
            elif pending.image:
                sources.append(pending.image)
            for src in sources:
                image_name = os.path.basename(getattr(src, "name", "") or "") or "maintenance.jpg"
                src.open("rb")
                try:
                    data = src.read()
                finally:
                    src.close()
                img_obj = MaintenanceImage(request=maintenance_request)
                img_obj.image = ContentFile(data, name=image_name)
                img_obj.save()

            pending.status = "approved"
            pending.approved_by = request.user
            pending.approved_at = now
            pending.save(update_fields=["status", "approved_by", "approved_at"])

            MaintenanceActionAudit.objects.create(
                request=maintenance_request,
                action="approve",
                performed_by=request.user,
                performed_at=now,
                previous_status="new",
                new_status=maintenance_request.status,
            )
            RequestLog.objects.create(
                request_id=pending.pk,
                request_type="maintenance",
                action="accepted",
                acted_by=request.user,
                details=f"Mobile accept: {pending.target_display}",
            )
            try:
                send_request_status_notification(pending, "accepted")
            except Exception:
                pass
            serialized = _serialize_request(maintenance_request)
            serialized["_moved_from_pending"] = True
            serialized["_pending_source_id"] = f"pr-{pending.pk}"
            return JsonResponse({"ok": True, "item": serialized})

        if action == "reject":
            reason = (payload.get("reason") or "").strip()
            pending.status = "rejected"
            pending.rejection_reason = reason
            pending.rejected_by = request.user
            pending.rejected_at = now
            pending.save(update_fields=["status", "rejection_reason", "rejected_by", "rejected_at"])
            RequestLog.objects.create(
                request_id=pending.pk,
                request_type="maintenance",
                action="rejected",
                acted_by=request.user,
                details=f"Mobile reject ({pending.target_display}): {reason}",
            )
            try:
                send_request_status_notification(pending, "rejected", reason=reason)
            except Exception:
                pass
            resp_item = _serialize_pending_report(pending)
            resp_item["_pending_action_done"] = "rejected"
            return JsonResponse({"ok": True, "item": resp_item})

        return JsonResponse({"ok": False, "message": "إجراء غير معروف."}, status=400)
