from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from staff.models import Employee

from .models import Car, CarDocument
from .services import assign_driver_to_car


class FleetPagesTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="manager", password="password")
        user.groups.add(Group.objects.get_or_create(name="Manager")[0])
        self.client.login(username="manager", password="password")
        self.car = Car.objects.create(plate_number="ABC-123", brand="Toyota", year=2024, status="available")
        self.other = Car.objects.create(plate_number="XYZ-999", brand="Nissan", year=2020, status="available")
        driver = Employee.objects.create(first_name="Salem", last_name="Driver", role="driver")
        assign_driver_to_car(car=self.car, driver=driver, start_odometer=100, created_by=user)

    def test_car_list_shows_current_driver(self):
        resp = self.client.get(reverse("fleet:car_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Salem Driver")
        self.assertContains(resp, "بدون سائق")  # the other car has no driver
        self.assertContains(resp, 'dir="rtl"')

    def test_car_list_ajax_returns_html_and_count(self):
        resp = self.client.get(reverse("fleet:car_list"), {"ajax": "1", "q": "XYZ"})
        data = resp.json()
        self.assertEqual(data["count"], 1)
        self.assertIn("XYZ-999", data["html"])
        self.assertNotIn("ABC-123", data["html"])

    def test_car_detail_tabs_and_document_states(self):
        today = timezone.localdate()
        CarDocument.objects.create(car=self.car, document_type="insurance", number="INS-1", expiry_date=today - timedelta(days=2))
        CarDocument.objects.create(car=self.car, document_type="inspection", number="REG-1", expiry_date=today + timedelta(days=10))
        resp = self.client.get(reverse("fleet:car_detail", kwargs={"pk": self.car.pk}))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'role="tablist"')
        for panel in ("overview", "documents", "maintenance", "costs", "accidents", "handovers"):
            self.assertContains(resp, f'aria-controls="panel-{panel}"')
        states = {d.number: d.state for d in resp.context["documents"]}
        self.assertEqual(states, {"INS-1": "expired", "REG-1": "expiring"})
        self.assertContains(resp, "منتهي")

    def test_car_detail_in_english(self):
        self.client.cookies["carflow_language"] = "en"
        resp = self.client.get(reverse("fleet:car_detail", kwargs={"pk": self.car.pk}))
        self.assertContains(resp, "Overview")
        self.assertContains(resp, 'dir="ltr"')

    def test_map_is_placeholder_without_car_data(self):
        resp = self.client.get(reverse("fleet:car_map"))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "ABC-123")
        self.assertContains(resp, "لا يتم تتبع مواقع المركبات بعد.")

    def test_handover_of_inactive_car_gives_translated_error(self):
        from django.core.exceptions import ValidationError
        from django.utils import translation

        self.other.status = "inactive"
        with translation.override("ar"), self.assertRaisesMessage(ValidationError, "المركبة غير نشطة."):
            assign_driver_to_car(car=self.other, driver=Employee.objects.get(), start_odometer=0)
