import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from fleet.models import Car
from pending_requests.models import PendingMaintenanceReport

from .models import MaintenanceRequest


class MobileFeedTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("admin", "admin@example.com", "password")
        self.client.force_login(self.user)
        self.car = Car.objects.create(plate_number="ABC 1", year=2022, status="assigned")

    def feed(self, **params):
        return self.client.get(reverse("maintenance:mobile_feed"), {"scope": "central", **params}).json()

    def act(self, name, pk, action):
        resp = self.client.post(
            reverse(f"maintenance:{name}", args=[pk, action]),
            json.dumps({"scope": "central"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)

    def add_request(self, **kwargs):
        return MaintenanceRequest.objects.create(
            car=self.car, title="Brakes", description="x", created_by=self.user, **kwargs
        )

    def test_counts_only_returns_version_without_items(self):
        self.add_request()
        data = self.feed(counts_only="1")
        self.assertNotIn("items", data)
        self.assertEqual(data["incoming_count"], 1)
        self.assertEqual(data["version"], self.feed()["version"])

    def test_version_changes_only_when_requests_change(self):
        first = self.feed(counts_only="1")["version"]
        self.assertEqual(self.feed(counts_only="1")["version"], first)
        PendingMaintenanceReport.objects.create(car=self.car, description="Leak")
        second = self.feed(counts_only="1")["version"]
        self.assertNotEqual(second, first)
        self.add_request()
        self.assertNotEqual(self.feed(counts_only="1")["version"], second)

    def test_incoming_pages_cover_every_request_once(self):
        for _ in range(20):
            self.add_request()
        first, second = self.feed(page=1), self.feed(page=2)
        self.assertTrue(first["has_more"])
        self.assertFalse(second["has_more"])
        ids = [item["id"] for item in first["items"] + second["items"]]
        self.assertEqual((len(ids), len(set(ids))), (20, 20))

    def test_completing_a_qr_request_restores_the_car_status(self):
        # The car has a driver, so it goes back to "assigned".
        from django.utils import timezone

        from staff.models import Employee

        driver = Employee.objects.create(first_name="Salem", role="driver")
        self.car.assignments.create(driver=driver, start_date=timezone.now(), start_odometer=0)
        report = PendingMaintenanceReport.objects.create(car=self.car, description="Leak")
        self.act("mobile_pending_action", report.pk, "approve")
        self.car.refresh_from_db()
        self.assertEqual(self.car.status, "maintenance")

        request = MaintenanceRequest.objects.get(pending_maintenance_report=report)
        self.act("mobile_action", request.pk, "complete")
        self.car.refresh_from_db()
        self.assertEqual(self.car.status, "assigned")

    def test_mobile_pages_offer_notifications(self):
        for name in ("mobile_central", "mobile_branch"):
            with self.subTest(name), self.settings(WEBPUSH_ENABLED=True, WEBPUSH_VAPID_PUBLIC_KEY="test-key"):
                resp = self.client.get(reverse(f"maintenance:{name}"))
                self.assertContains(resp, "data-notifications-toggle")
                self.assertContains(resp, 'data-public-key="test-key"')
                self.assertContains(resp, "js/notifications.js")
                self.assertContains(resp, 'name="csrf-token"')
            with self.subTest(f"{name} without push"), self.settings(WEBPUSH_ENABLED=False):
                self.assertNotContains(self.client.get(reverse(f"maintenance:{name}")), "data-push-card")
