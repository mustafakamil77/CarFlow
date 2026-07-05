from datetime import date

from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse

from fleet.models import Car
from staff.models import Employee

from .models import DriverAssignment


class AuthTemplatesSmokeTests(TestCase):
    def test_login_template_renders(self):
        resp = self.client.get(reverse("login"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'name="viewport"')


class DriverAssignmentConstraintTests(TestCase):
    def setUp(self):
        self.driver = Employee.objects.create(first_name="Ali", last_name="Driver", role="driver")
        self.car = Car.objects.create(
            plate_number="ASSIGN-001",
            brand="Toyota",
            vehicle_type="Sedan",
            year=2025,
            vin="VIN-ASSIGN-001",
            status="available",
        )

    def test_allows_multiple_inactive_history_rows_for_same_driver_and_car(self):
        DriverAssignment.objects.create(
            driver=self.driver,
            car=self.car,
            start_date=date(2026, 1, 1),
            end_date=date(2026, 1, 2),
            active=False,
        )
        DriverAssignment.objects.create(
            driver=self.driver,
            car=self.car,
            start_date=date(2026, 2, 1),
            end_date=date(2026, 2, 2),
            active=False,
        )

        self.assertEqual(
            DriverAssignment.objects.filter(driver=self.driver, car=self.car, active=False).count(),
            2,
        )

    def test_blocks_multiple_active_rows_for_same_driver_and_car(self):
        DriverAssignment.objects.create(
            driver=self.driver,
            car=self.car,
            start_date=date(2026, 3, 1),
            active=True,
        )

        with self.assertRaises(IntegrityError):
            DriverAssignment.objects.create(
                driver=self.driver,
                car=self.car,
                start_date=date(2026, 3, 2),
                active=True,
            )
