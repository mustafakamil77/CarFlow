import logging

from django.conf import settings
from django.db import transaction
from django.urls import reverse

from . import recipients
from .models import Notification

logger = logging.getLogger(__name__)


def notify(users, kind, *, params=None, url="", exclude=None):
    """Create one notification per user (skipping ``exclude``) and queue
    Web Push delivery once the surrounding transaction commits."""
    exclude_id = getattr(exclude, "pk", None)
    seen, rows = set(), []
    for user in users:
        if user.pk in seen or user.pk == exclude_id:
            continue
        seen.add(user.pk)
        rows.append(Notification(recipient=user, kind=kind, params=params or {}, url=url))
    if not rows:
        return []
    created = Notification.objects.bulk_create(rows)
    ids = [n.pk for n in created]
    transaction.on_commit(lambda: _queue_push(ids))
    return created


def _queue_push(ids):
    if not getattr(settings, "WEBPUSH_ENABLED", False):
        return
    try:
        from django_q.tasks import async_task

        async_task("notifications.push.deliver", ids)
    except Exception:  # queue unavailable: in-app notifications still exist
        logger.exception("Could not queue web push for notifications %s", ids)


def _request_params(request):
    return {
        "request_id": request.pk,
        "target": request.get_target_display(),
        "title": request.title,
    }


def notify_new_maintenance_request(request):
    notify(
        recipients.maintenance_staff_for(car_id=request.car_id, branch_id=request.branch_id),
        Notification.Kind.MAINTENANCE_NEW,
        params=_request_params(request),
        url=reverse("maintenance:request_detail", kwargs={"pk": request.pk}),
        exclude=request.created_by,
    )


def notify_maintenance_completed(request, *, by=None):
    notify(
        recipients.fleet_managers(),
        Notification.Kind.MAINTENANCE_COMPLETED,
        params=_request_params(request),
        url=reverse("maintenance:request_detail", kwargs={"pk": request.pk}),
        exclude=by,
    )


def notify_new_pending_maintenance(report):
    notify(
        recipients.maintenance_staff_for(car_id=report.car_id, branch_id=report.branch_id),
        Notification.Kind.PENDING_MAINTENANCE_NEW,
        params={"pending_id": report.pk, "target": report.target_display, "title": report.title or ""},
        url=reverse(
            "pending_requests:request_detail", kwargs={"request_type": "maintenance", "pk": report.pk}
        ),
    )
