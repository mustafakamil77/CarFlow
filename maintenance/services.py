"""Keeps a car's status in step with its maintenance requests.

Every screen that opens or closes a request (desktop pages and mobile app)
goes through these two functions.
"""

from .models import MaintenanceRequest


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
