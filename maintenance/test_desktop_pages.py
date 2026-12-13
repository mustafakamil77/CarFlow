import tempfile

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.testing import with_groups
from fleet.models import Branch, Car
from pending_requests.models import PendingMaintenanceReport

from .models import MaintenanceImage, MaintenanceRequest

GIF = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,"
    b"\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class DesktopPagesTests(TestCase):
    def setUp(self):
        self.user = self.staff("Central Maintenance Admin")
        self.client.force_login(self.user)
        self.car = Car.objects.create(plate_number="ABC 1", year=2022, status="available")
        self.report = PendingMaintenanceReport.objects.create(car=self.car, title="Brakes", description="x")
        self.req = MaintenanceRequest.objects.create(
            car=self.car, title="Brakes", description="Noise", pending_maintenance_report=self.report
        )

    def staff(self, *groups):
        return with_groups(get_user_model().objects.create_user("-".join(groups)), *groups)

    def url(self, name, pk=None):
        return reverse(f"maintenance:{name}", args=[pk or self.req.pk])

    def reload(self):
        for obj in (self.req, self.car, self.report):
            obj.refresh_from_db()

    def test_every_page_opens_in_both_languages(self):
        image = MaintenanceImage.objects.create(request=self.req, image=SimpleUploadedFile("a.gif", GIF))
        branch = Branch.objects.create(name="Olaya")
        branch_req = MaintenanceRequest.objects.create(branch=branch, title="Door", description="x")
        self.client.force_login(self.staff("Maintenance Manager"))
        names = ["detail", "edit", "complete", "reject", "reopen", "delete", "completion_delete", "report"]
        urls = [self.url(f"request_{name}", pk) for name in names for pk in (self.req.pk, branch_req.pk)]
        urls += [
            self.url("image_upload"),
            self.url("image_delete", image.pk),
            self.url("request_create_for_car", self.car.pk),
            reverse("maintenance:request_create"),
            reverse("maintenance:request_list"),
            reverse("maintenance:branch_request_list"),
        ]
        for status in ("new", "completed", "rejected"):
            MaintenanceRequest.objects.update(status=status)
            for language in ("ar", "en"):
                self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
                for url in urls:
                    with self.subTest(url, status=status, language=language):
                        response = self.client.get(url)
                        self.assertEqual(response.status_code, 200)
                        if not url.endswith("/report/"):  # printed in Arabic only
                            self.assertContains(response, f'lang="{language}"')

    def test_approve(self):
        self.assertContains(self.client.get(self.url("request_detail")), self.url("request_approve"))
        self.client.post(self.url("request_approve"))
        self.reload()
        self.assertEqual((self.req.status, self.req.approved_by), ("in_progress", self.user))
        self.assertEqual(self.car.status, "maintenance")
        self.assertEqual(self.report.status, "approved")
        self.assertNotContains(self.client.get(self.url("request_detail")), self.url("request_approve"))
        # A second click changes and logs nothing.
        self.client.post(self.url("request_approve"))
        self.assertEqual([log.action for log in self.req.audit_logs.all()], ["approve"])

    def test_reject_needs_a_reason(self):
        self.assertEqual(self.client.post(self.url("request_reject"), {"reason": " "}).status_code, 200)
        self.reload()
        self.assertEqual(self.req.status, "new")
        self.client.post(self.url("request_reject"), {"reason": "Duplicate"})
        self.reload()
        self.assertEqual((self.req.status, self.req.rejection_reason), ("rejected", "Duplicate"))
        self.assertEqual(self.report.status, "rejected")
        self.assertContains(self.client.get(self.url("request_detail")), "Duplicate")

    def test_complete_then_remove_the_completion(self):
        MaintenanceImage.objects.create(request=self.req, image=SimpleUploadedFile("before.gif", GIF))
        self.client.post(self.url("request_approve"))
        self.client.post(
            self.url("request_complete"),
            {"completion_comment": "New pads", "images": [SimpleUploadedFile("after.gif", GIF)]},
        )
        self.reload()
        self.assertEqual((self.req.status, self.req.completion_comment), ("completed", "New pads"))
        self.assertEqual((self.car.status, self.req.images.count()), ("available", 2))
        self.client.post(self.url("request_completion_delete"))
        self.reload()
        self.assertEqual((self.req.status, self.req.completion_comment), ("in_progress", ""))
        self.assertEqual((self.car.status, self.req.images.count()), ("maintenance", 1))
        self.assertEqual([log.action for log in self.req.audit_logs.all()], ["reopen", "complete", "approve"])

    def test_status_changed_on_the_edit_page_is_logged(self):
        self.client.post(
            self.url("request_edit"), {"title": "Brake pads", "description": "Noise", "status": "in_progress"}
        )
        self.reload()
        self.assertEqual((self.req.title, self.req.status), ("Brake pads", "in_progress"))
        log = self.req.audit_logs.get()
        self.assertEqual((log.action, log.previous_status, log.new_status), ("approve", "new", "in_progress"))

    def test_other_staff_cannot_approve_or_reject(self):
        for group in ("Branch Maintenance Manager", "Driver", "Fleet Manager"):
            user = self.staff(group)
            self.client.force_login(user)
            for name in ("request_approve", "request_reject"):
                with self.subTest(group, page=name):
                    self.assertEqual(self.client.post(self.url(name), {"reason": "x"}).status_code, 403)
        # A fleet manager may look, without buttons that would be refused.
        self.assertNotContains(self.client.get(self.url("request_detail")), self.url("request_approve"))
        self.reload()
        self.assertEqual(self.req.status, "new")

    def test_new_request_needs_a_vehicle(self):
        response = self.client.post(reverse("maintenance:request_create"), {"title": "x", "description": "x"})
        self.assertIn("car", response.context["form"].errors)

    def test_search_and_filters(self):
        MaintenanceRequest.objects.create(car=self.car, title="Old", description="x", status="rejected")
        done = MaintenanceRequest.objects.create(car=self.car, title="Done", description="x", status="completed")
        cases = [
            ({}, 2), ({"include_completed": "1"}, 3), ({"status": "rejected"}, 1), ({"q": "مرفوض"}, 1),
            ({"q": "noise"}, 1), ({"q": "Completed"}, 1), ({"q": str(done.pk), "status": "completed"}, 1),
            ({"region": "x"}, 2),
        ]
        for params, count in cases:
            with self.subTest(params):
                data = self.client.get(reverse("maintenance:request_list"), {**params, "ajax": "1"}).json()
                self.assertEqual(data["count"], count)
                self.assertNotIn("ajax=1", data["html"])
