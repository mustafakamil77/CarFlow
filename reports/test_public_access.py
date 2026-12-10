"""Public surface: uploaded files need login; QR endpoints are scoped, rate
limited and never leak internal errors."""

import shutil
import tempfile
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from fleet.models import Branch, Car, CarDocument
from pending_requests.models import PendingMaintenanceReport, PendingMileageReport

PLAIN_STATIC = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


def png(name="x.png"):
    buf = BytesIO()
    Image.new("RGB", (20, 20), (200, 30, 30)).save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


class PublicAccessTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._media = tempfile.mkdtemp()
        cls._override = override_settings(MEDIA_ROOT=cls._media, STORAGES=PLAIN_STATIC)
        cls._override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        cache.clear()
        self.car = Car.objects.create(plate_number="QR-1", brand="Toyota", vehicle_type="Sedan", year=2024, status="available", qr_enabled=True)
        self.other_car = Car.objects.create(plate_number="QR-2", brand="Toyota", vehicle_type="Sedan", year=2024, status="available", qr_enabled=True)
        self.doc = CarDocument.objects.create(car=self.car, document_type="insurance", number="INS-1", image=png())
        self.other_doc = CarDocument.objects.create(car=self.other_car, document_type="insurance", number="INS-2", image=png())


class MediaProtectionTests(PublicAccessTestCase):
    def media_url(self):
        return "/media/" + self.doc.image.name

    def test_anonymous_cannot_download_uploaded_files(self):
        resp = self.client.get(self.media_url())
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login/", resp["Location"])

    def test_logged_in_user_can_download_with_safe_headers(self):
        self.client.force_login(get_user_model().objects.create_user(username="u", password="x"))
        resp = self.client.get(self.media_url())
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["X-Content-Type-Options"], "nosniff")
        self.assertIn("sandbox", resp["Content-Security-Policy"])


class QRDocumentImageTests(PublicAccessTestCase):
    def url(self, token, doc):
        return reverse("qr_document_image", kwargs={"token": token, "doc_id": doc.pk})

    def test_token_unlocks_only_its_own_cars_documents(self):
        self.assertEqual(self.client.get(self.url(self.car.qr_token, self.doc)).status_code, 200)
        self.assertEqual(self.client.get(self.url(self.car.qr_token, self.other_doc)).status_code, 404)
        self.assertEqual(self.client.get(self.url("x" * 43, self.doc)).status_code, 404)

    def test_disabled_qr_blocks_documents(self):
        Car.objects.filter(pk=self.car.pk).update(qr_enabled=False)
        self.assertEqual(self.client.get(self.url(self.car.qr_token, self.doc)).status_code, 404)

    def test_qr_page_links_documents_through_token_route(self):
        resp = self.client.get(reverse("qr_vehicle_report", kwargs={"token": self.car.qr_token}))
        self.assertEqual(resp.status_code, 200)
        image_url = resp.context["documents"][0]["image_url"]
        self.assertEqual(image_url, self.url(self.car.qr_token, self.doc))
        self.assertNotContains(resp, "/media/")


class QRSubmissionHardeningTests(PublicAccessTestCase):
    def maintenance_url(self):
        return reverse("api_qr_maintenance", kwargs={"token": self.car.qr_token})

    @override_settings(RATELIMIT_ENABLED=True, QR_RATELIMIT_PER_IP=(2, 60), QR_RATELIMIT_PER_TOKEN=(100, 60))
    def test_rate_limit_per_ip(self):
        codes = [
            self.client.post(self.maintenance_url(), data={"description": "Brakes squeak", "images": [png()]}).status_code
            for _ in range(3)
        ]
        self.assertEqual(codes, [200, 200, 429])
        self.assertEqual(PendingMaintenanceReport.objects.count(), 2)

    @override_settings(RATELIMIT_ENABLED=True, QR_RATELIMIT_PER_IP=(100, 60), QR_RATELIMIT_PER_TOKEN=(1, 60))
    def test_rate_limit_per_token(self):
        url = reverse("api_qr_mileage", kwargs={"token": self.car.qr_token})
        first = self.client.post(url, data={"mileage": 100, "odometerImage": png()})
        second = self.client.post(url, data={"mileage": 101, "odometerImage": png()})
        self.assertEqual((first.status_code, second.status_code), (200, 429))
        # Another car's token has its own budget.
        other = reverse("api_qr_mileage", kwargs={"token": self.other_car.qr_token})
        self.assertEqual(self.client.post(other, data={"mileage": 5, "odometerImage": png()}).status_code, 200)

    def test_internal_errors_are_not_leaked(self):
        with patch.object(PendingMaintenanceReport.objects, "create", side_effect=RuntimeError("secret internal path")):
            with self.assertLogs("reports.views", level="ERROR"):
                resp = self.client.post(self.maintenance_url(), data={"description": "Brakes squeak", "images": [png()]})
        self.assertEqual(resp.status_code, 500)
        self.assertNotIn("secret", resp.json()["error"])

    def test_invalid_image_message_is_shown(self):
        bad = SimpleUploadedFile("a.png", b"not an image", content_type="image/png")
        resp = self.client.post(self.maintenance_url(), data={"description": "Brakes squeak", "images": [bad]})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(PendingMaintenanceReport.objects.count(), 0)

    def test_mileage_without_image_leaves_no_record(self):
        url = reverse("api_qr_mileage", kwargs={"token": self.car.qr_token})
        resp = self.client.post(url, data={"mileage": 100})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(PendingMileageReport.objects.exists())

    def test_branch_submission_still_works(self):
        branch = Branch.objects.create(name="BR-1", legal_name="BR-1 LLC", qr_enabled=True)
        url = reverse("api_qr_branch_maintenance", kwargs={"token": branch.qr_token})
        resp = self.client.post(url, data={"description": "Door broken", "images": [png()]})
        self.assertEqual(resp.status_code, 200)
