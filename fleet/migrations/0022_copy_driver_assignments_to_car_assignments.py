"""Make CarAssignment the single source of truth for driver assignments.

Handover/return always wrote both models; only the manual
accounts/assignments/new/ page created a DriverAssignment alone. Copy every
DriverAssignment that has no CarAssignment twin (same car, driver and start
day) so no assignment history is lost before DriverAssignment is dropped.
"""

from datetime import datetime, time

from django.db import migrations
from django.utils import timezone

NOTE = "[migrated from manual assignment]"


def _aware(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def copy_assignments(apps, schema_editor):
    DriverAssignment = apps.get_model("accounts", "DriverAssignment")
    CarAssignment = apps.get_model("fleet", "CarAssignment")

    today = timezone.localdate()
    for da in DriverAssignment.objects.select_related("car").order_by("start_date", "pk"):
        has_twin = CarAssignment.objects.filter(
            car_id=da.car_id, driver_id=da.driver_id, start_date__date=da.start_date
        ).exists()
        if has_twin:
            continue

        car_has_open = CarAssignment.objects.filter(car_id=da.car_id, end_date__isnull=True).exists()
        keep_open = da.active and da.end_date is None and not car_has_open
        if keep_open:
            end_date = None
        else:
            # Inactive history, or an active row that conflicts with an open
            # handover on the same car: keep it, closed.
            end_date = _aware(da.end_date or (today if da.active else da.start_date))

        notes = f"{da.notes} {NOTE}".strip() if da.notes else NOTE
        CarAssignment.objects.create(
            car_id=da.car_id,
            driver_id=da.driver_id,
            start_date=_aware(da.start_date),
            end_date=end_date,
            start_odometer=getattr(da.car, "current_mileage", 0) or 0,
            notes=notes,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0005_alter_driverassignment_unique_active_constraint"),
        ("fleet", "0021_branch_branchdocument"),
    ]

    operations = [
        migrations.RunPython(copy_assignments, migrations.RunPython.noop),
    ]
