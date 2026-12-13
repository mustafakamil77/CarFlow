from django.core.management.base import BaseCommand, CommandError

from fleet.models import Car
from maintenance.models import MaintenanceRequest
from maintenance.services import has_open_maintenance


class Command(BaseCommand):
    help = (
        "List cars marked as in maintenance although every maintenance request "
        "is closed. Changes nothing unless --apply is given with car ids."
    )

    def add_arguments(self, parser):
        parser.add_argument("--apply", nargs="+", type=int, metavar="CAR_ID", help="Release these cars.")

    def handle(self, *args, apply=None, **options):
        stuck = {
            car.pk: car
            for car in Car.objects.filter(status="maintenance").order_by("plate_number")
            if not has_open_maintenance(car)
        }
        unknown = sorted(set(apply or []) - set(stuck))
        if unknown:
            raise CommandError(f"Not stuck in maintenance, nothing changed: {unknown}")

        for car in stuck.values():
            last = MaintenanceRequest.objects.filter(car=car).order_by("-created_at").first()
            assigned = car.assignments.filter(end_date__isnull=True).exists()
            new_status = "assigned" if assigned else "available"
            note = f"last request #{last.pk} {last.status}" if last else "no requests: set by hand?"
            line = f"id={car.pk} | {car.plate_number} | -> {new_status} | {note}"
            if apply and car.pk in apply:
                car.status = new_status
                car.save(update_fields=["status"])
                line += " | CHANGED"
            self.stdout.write(line)
        self.stdout.write(f"{len(stuck)} stuck, {len(apply or [])} changed")
