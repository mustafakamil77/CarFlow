import json
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import translation

from accounts.testing import with_groups
from fleet.models import Branch, Car
from maintenance.models import MaintenanceRequest
from pending_requests.models import PendingMaintenanceReport
from staff.models import Employee

from . import push
from .models import Notification, PushSubscription

User = get_user_model()
PUSH_ON = {
    "WEBPUSH_ENABLED": True,
    "WEBPUSH_VAPID_PUBLIC_KEY": "public",
    "WEBPUSH_VAPID_PRIVATE_KEY": "private",
    "WEBPUSH_VAPID_SUBJECT": "mailto:test@example.com",
}


def make_user(username, *groups):
    return with_groups(User.objects.create_user(username, password="pw"), *groups)


class NotificationFixtures(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.central = make_user("central", "Central Maintenance Admin")
        cls.legacy = make_user("legacy", "Maintenance Manager")
        cls.fleet = make_user("fleet", "Fleet Manager")
        cls.admin = make_user("admin", "Admin")
        cls.driver = make_user("driver", "Driver")

        cls.branch = Branch.objects.create(name="North", legal_name="North LLC")
        cls.other_branch = Branch.objects.create(name="South", legal_name="South LLC")
        cls.branch_mgr = make_user("branch-mgr", "Branch Maintenance Manager")
        cls.other_branch_mgr = make_user("other-branch-mgr", "Branch Maintenance Manager")
        cls.unscoped_branch_mgr = make_user("unscoped-branch-mgr", "Branch Maintenance Manager")
        Employee.objects.create(user=cls.branch_mgr, first_name="B", role="staff").managed_branches.add(cls.branch)
        Employee.objects.create(user=cls.other_branch_mgr, first_name="O", role="staff").managed_branches.add(
            cls.other_branch
        )

        cls.car = Car.objects.create(plate_number="ABC-1", brand="Toyota", vehicle_type="Sedan", year=2024, status="available")

    def recipients(self, kind):
        return set(Notification.objects.filter(kind=kind).values_list("recipient__username", flat=True))


class RecipientTests(NotificationFixtures):
    def test_new_car_request_goes_to_central_maintenance(self):
        with self.captureOnCommitCallbacks(execute=True):
            MaintenanceRequest.objects.create(car=self.car, title="Brakes", description="x", created_by=self.legacy)
        # The creator is not told about their own request.
        self.assertEqual(self.recipients(Notification.Kind.MAINTENANCE_NEW), {"central"})

    def test_new_branch_request_goes_to_that_branch_manager(self):
        MaintenanceRequest.objects.create(branch=self.branch, title="AC", description="x", created_by=self.driver)
        self.assertEqual(
            self.recipients(Notification.Kind.MAINTENANCE_NEW),
            {"branch-mgr", "unscoped-branch-mgr", "legacy"},
        )

    def test_request_created_already_approved_is_not_announced(self):
        MaintenanceRequest.objects.create(car=self.car, title="From QR", description="x", status="approved")
        self.assertFalse(Notification.objects.exists())

    def test_completion_goes_to_fleet_managers_once(self):
        req = MaintenanceRequest.objects.create(car=self.car, title="Oil", description="x", status="in_progress")
        req.status = "completed"
        req._changed_by = self.admin
        req.save()
        self.assertEqual(self.recipients(Notification.Kind.MAINTENANCE_COMPLETED), {"fleet"})

        req.completion_comment = "done"
        req.save()  # still completed: no second notification
        self.assertEqual(Notification.objects.filter(kind=Notification.Kind.MAINTENANCE_COMPLETED).count(), 1)

    def test_new_qr_report_goes_to_maintenance_staff(self):
        report = PendingMaintenanceReport.objects.create(branch=self.other_branch, description="Leak")
        self.assertEqual(
            self.recipients(Notification.Kind.PENDING_MAINTENANCE_NEW),
            {"other-branch-mgr", "unscoped-branch-mgr", "legacy"},
        )
        notification = Notification.objects.filter(recipient=self.legacy).get()
        self.assertEqual(notification.url, f"/pending-requests/maintenance/{report.pk}/")

    def test_text_follows_the_readers_language(self):
        MaintenanceRequest.objects.create(car=self.car, title="Brakes", description="x")
        notification = Notification.objects.filter(recipient=self.central).get()
        with translation.override("en"):
            self.assertEqual(notification.title, "New maintenance request")
            self.assertEqual(notification.body, "ABC-1: Brakes")
        with translation.override("ar"):
            self.assertEqual(notification.title, "طلب صيانة جديد")


class CompletionViewTests(NotificationFixtures):
    def test_completing_from_the_web_form_notifies_fleet_managers_but_not_the_actor(self):
        req = MaintenanceRequest.objects.create(car=self.car, title="Oil", description="x", status="in_progress")
        self.client.force_login(self.admin)
        response = self.client.post(f"/maintenance/requests/{req.pk}/complete/", {"completion_comment": "ok"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.recipients(Notification.Kind.MAINTENANCE_COMPLETED), {"fleet"})


class InboxViewTests(NotificationFixtures):
    def setUp(self):
        self.mine = Notification.objects.create(
            recipient=self.fleet, kind=Notification.Kind.MAINTENANCE_COMPLETED,
            params={"target": "ABC-1", "title": "Oil"}, url="/maintenance/requests/1/",
        )
        self.client.force_login(self.fleet)

    def test_bell_shows_unread_count_and_items(self):
        response = self.client.get("/")
        self.assertContains(response, "data-notifications-badge")
        self.assertContains(response, "ABC-1: Oil")
        self.assertEqual(self.client.get("/notifications/api/unread/").json(), {"count": 1})

    def test_open_marks_read_and_redirects(self):
        response = self.client.get(f"/notifications/{self.mine.pk}/open/")
        self.assertRedirects(response, "/maintenance/requests/1/", fetch_redirect_response=False)
        self.mine.refresh_from_db()
        self.assertTrue(self.mine.is_read)

    def test_external_link_is_not_followed(self):
        self.mine.url = "https://evil.example/"
        self.mine.save()
        response = self.client.get(f"/notifications/{self.mine.pk}/open/")
        self.assertRedirects(response, "/notifications/", fetch_redirect_response=False)

    def test_cannot_open_someone_elses_notification(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(f"/notifications/{self.mine.pk}/open/").status_code, 404)

    def test_mark_all_read(self):
        self.client.post("/notifications/read-all/", {"next": "https://evil.example/"})
        self.assertFalse(Notification.objects.filter(read_at__isnull=True).exists())

    def test_list_page(self):
        response = self.client.get("/notifications/")
        self.assertContains(response, "ABC-1: Oil")


class PushSubscriptionViewTests(NotificationFixtures):
    payload = {"endpoint": "https://push.example/abc", "keys": {"p256dh": "key", "auth": "secret"}}

    def setUp(self):
        self.client.force_login(self.fleet)

    def post(self, url, data):
        return self.client.post(url, json.dumps(data), content_type="application/json")

    def test_disabled_without_vapid_keys(self):
        self.assertEqual(self.post("/notifications/api/push/subscribe/", self.payload).status_code, 503)

    @override_settings(**PUSH_ON)
    def test_subscribe_and_unsubscribe(self):
        self.client.cookies["carflow_language"] = "en"
        self.assertEqual(self.post("/notifications/api/push/subscribe/", self.payload).status_code, 200)
        subscription = PushSubscription.objects.get()
        self.assertEqual((subscription.user, subscription.language), (self.fleet, "en"))

        self.client.force_login(self.admin)  # cannot remove another user's device
        self.post("/notifications/api/push/unsubscribe/", {"endpoint": self.payload["endpoint"]})
        self.assertTrue(PushSubscription.objects.exists())

        self.client.force_login(self.fleet)
        self.post("/notifications/api/push/unsubscribe/", {"endpoint": self.payload["endpoint"]})
        self.assertFalse(PushSubscription.objects.exists())

    @override_settings(**PUSH_ON)
    def test_rejects_non_https_endpoint(self):
        bad = {**self.payload, "endpoint": "http://push.example/abc"}
        self.assertEqual(self.post("/notifications/api/push/subscribe/", bad).status_code, 400)


@override_settings(**PUSH_ON)
class PushDeliveryTests(NotificationFixtures):
    def setUp(self):
        self.subscription = PushSubscription.objects.create(
            user=self.central, endpoint="https://push.example/1", p256dh="k", auth="a", language="en"
        )

    def test_new_request_queues_push_after_commit(self):
        with mock.patch("django_q.tasks.async_task") as async_task, self.captureOnCommitCallbacks(execute=True):
            MaintenanceRequest.objects.create(car=self.car, title="Brakes", description="x")
        async_task.assert_called_once()
        self.assertEqual(async_task.call_args.args[0], "notifications.push.deliver")

    def test_deliver_sends_in_subscription_language(self):
        MaintenanceRequest.objects.create(car=self.car, title="Brakes", description="x")
        ids = list(Notification.objects.values_list("pk", flat=True))
        with mock.patch("pywebpush.webpush") as webpush:
            self.assertEqual(push.deliver(ids), 1)
        data = json.loads(webpush.call_args.kwargs["data"])
        self.assertEqual(data["title"], "New maintenance request")
        self.assertEqual(data["dir"], "ltr")
        self.assertTrue(data["url"].startswith("/maintenance/requests/"))

    def test_gone_subscription_is_deleted(self):
        from pywebpush import WebPushException

        MaintenanceRequest.objects.create(car=self.car, title="Brakes", description="x")
        ids = list(Notification.objects.values_list("pk", flat=True))
        gone = WebPushException("gone", response=mock.Mock(status_code=410))
        with mock.patch("pywebpush.webpush", side_effect=gone):
            self.assertEqual(push.deliver(ids), 0)
        self.assertFalse(PushSubscription.objects.exists())


class VapidCommandTests(TestCase):
    def test_writes_usable_keys_to_env_file(self):
        from py_vapid import Vapid

        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text("DEBUG=1", encoding="utf-8")
            call_command("generate_vapid_keys", env_file=str(env), stdout=mock.Mock())
            values = dict(
                line.split("=", 1) for line in env.read_text(encoding="utf-8").splitlines() if "=" in line
            )
        self.assertEqual(values["DEBUG"], "1")
        vapid = Vapid.from_string(values["WEBPUSH_VAPID_PRIVATE_KEY"])
        headers = vapid.sign({"aud": "https://push.example", "sub": "mailto:test@example.com"})
        self.assertIn("Authorization", headers)
