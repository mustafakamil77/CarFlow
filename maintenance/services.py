"""What happens when a maintenance request changes state.

Every screen that opens or closes a request (desktop pages and mobile app)
goes through here, so the car's status, the QR report behind the request and
the action log always agree with the request.
"""

from django.db import transaction
from django.utils import timezone

from .models import MaintenanceActionAudit, MaintenanceRequest

# action -> (statuses it may start from, resulting status)
ACTIONS = {
    "approve": ({"new", "rejected"}, "in_progress"),
    "reject": ({"new", "approved", "in_progress"}, "rejected"),
    "start": ({"approved"}, "in_progress"),
    "complete": ({"approved", "in_progress"}, "completed"),
    "reopen": ({"completed", "rejected"}, "in_progress"),
}


def can_do(request, action):
    return request.status in ACTIONS[action][0]


@transaction.atomic
def perform_action(request, action, user, *, notes="", at=None, status=None):
    """Apply an action and record who did it and when.

    ``notes`` is the rejection reason or the completion comment, ``at`` the
    completion time, ``status`` overrides the resulting status. Callers check
    ``can_do`` first where the action is offered as a button.
    """
    now = timezone.now()
    previous_status = request.status
    request.status = status or ACTIONS[action][1]

    if action == "approve":
        request.approved_by, request.approved_at = user, now
    rejected = action == "reject"
    request.rejection_reason = notes if rejected else ""
    request.rejected_by, request.rejected_at = (user, now) if rejected else (None, None)
    completed = action == "complete"
    request.completion_comment = notes if completed else ""
    request.completed_at = (at or now) if completed else None

    request._changed_by = user  # not notified about their own action
    request.save()
    if request.status in MaintenanceRequest.CLOSED_STATUSES:
        finish_car_maintenance(request)
    else:
        start_car_maintenance(request)

    MaintenanceActionAudit.objects.create(
        request=request,
        action=action,
        performed_by=user,
        performed_at=now,
        previous_status=previous_status,
        new_status=request.status,
        notes=notes,
    )

    report = request.pending_maintenance_report
    if report is not None and action == "approve":
        report.status, report.approved_by, report.approved_at = "approved", user, now
        report.save(update_fields=["status", "approved_by", "approved_at"])
    elif report is not None and rejected:
        report.status, report.rejection_reason = "rejected", notes
        report.rejected_by, report.rejected_at = user, now
        report.save(update_fields=["status", "rejection_reason", "rejected_by", "rejected_at"])


def has_open_maintenance(car, *, exclude=None):
    """True while any request of the car is neither completed nor rejected."""
    requests = car.maintenance_requests.exclude(status__in=MaintenanceRequest.CLOSED_STATUSES)
    if exclude is not None:
        requests = requests.exclude(pk=exclude.pk)
    return requests.exists()


def start_car_maintenance(request):
    """The request is open: put its car in maintenance (inactive cars stay so)."""
    car = request.car
    if car is None or car.status in {"maintenance", "inactive"}:
        return
    request.previous_car_status = car.status
    request.save(update_fields=["previous_car_status"])
    car.status = "maintenance"
    car.save(update_fields=["status"])


def finish_car_maintenance(request):
    """The request was closed or is about to be deleted: release its car,
    unless another request is still open.

    The new status comes from the car's handovers, not from a remembered
    value, so it is right however many requests the car had.
    """
    car = request.car
    if car is None or car.status != "maintenance" or has_open_maintenance(car, exclude=request):
        return
    if request.previous_car_status == "inactive":
        car.status = "inactive"
    elif car.assignments.filter(end_date__isnull=True).exists():
        car.status = "assigned"
    else:
        car.status = "available"
    car.save(update_fields=["status"])
