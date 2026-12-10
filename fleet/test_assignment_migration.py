"""The data migration must keep every assignment before DriverAssignment is dropped."""

from datetime import date, datetime

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

BEFORE = [("accounts", "0005_alter_driverassignment_unique_active_constraint"), ("fleet", "0021_branch_branchdocument")]
AFTER = [("accounts", "0006_delete_driverassignment"), ("fleet", "0022_copy_driver_assignments_to_car_assignments")]


class CopyDriverAssignmentsMigrationTests(TransactionTestCase):
    def setUp(self):
        executor = MigrationExecutor(connection)
        executor.migrate(BEFORE)
        apps = executor.loader.project_state(BEFORE).apps
        Car = apps.get_model("fleet", "Car")
        Employee = apps.get_model("staff", "Employee")
        DA = apps.get_model("accounts", "DriverAssignment")
        CA = apps.get_model("fleet", "CarAssignment")

        def car(plate, mileage=0):
            return Car.objects.create(plate_number=plate, brand="T", vehicle_type="Sedan", year=2024, status="available", current_mileage=mileage)

        ali = Employee.objects.create(first_name="Ali", role="driver")
        omar = Employee.objects.create(first_name="Omar", role="driver")
        self.c_twin, self.c_manual, self.c_history, self.c_conflict = car("TWIN"), car("MANUAL", 5000), car("HIST"), car("CONFLICT")

        # 1. Written by handover: both rows exist -> nothing to copy.
        CA.objects.create(car=self.c_twin, driver=ali, start_date=timezone.make_aware(datetime(2026, 3, 1, 10)), start_odometer=100)
        DA.objects.create(car=self.c_twin, driver=ali, start_date=date(2026, 3, 1), active=True)
        # 2. Manual active assignment only -> becomes an open CarAssignment.
        DA.objects.create(car=self.c_manual, driver=omar, start_date=date(2026, 4, 1), active=True, notes="by hand")
        # 3. Manual finished assignment -> kept as closed history.
        DA.objects.create(car=self.c_history, driver=ali, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31), active=False)
        # 4. Manual active row on a car that already has an open handover for
        #    someone else -> kept, but closed (a car has one current driver).
        CA.objects.create(car=self.c_conflict, driver=ali, start_date=timezone.make_aware(datetime(2026, 5, 1, 9)), start_odometer=1)
        DA.objects.create(car=self.c_conflict, driver=omar, start_date=date(2026, 5, 2), active=True)

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(AFTER)
        self.apps = executor.loader.project_state(AFTER).apps

    def tearDown(self):
        # Leave the test database fully migrated for the next tests.
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_assignments_are_preserved(self):
        CA = self.apps.get_model("fleet", "CarAssignment")
        self.assertEqual(CA.objects.filter(car_id=self.c_twin.pk).count(), 1)

        manual = CA.objects.get(car_id=self.c_manual.pk)
        self.assertIsNone(manual.end_date)
        self.assertEqual(manual.start_odometer, 5000)
        self.assertEqual(timezone.localtime(manual.start_date).date(), date(2026, 4, 1))
        self.assertIn("by hand", manual.notes)
        self.assertIn("migrated", manual.notes)

        history = CA.objects.get(car_id=self.c_history.pk)
        self.assertEqual(timezone.localtime(history.end_date).date(), date(2026, 1, 31))

        conflict = CA.objects.filter(car_id=self.c_conflict.pk)
        self.assertEqual(conflict.count(), 2)
        self.assertEqual(conflict.filter(end_date__isnull=True).count(), 1)
        self.assertEqual(conflict.get(end_date__isnull=True).driver.first_name, "Ali")
