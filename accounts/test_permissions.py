"""Role-based access tests: each role can reach what it needs and nothing else."""

from datetime import date

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.test.client import RequestFactory
from django.urls import reverse

from accounts.models import DriverAssignment
from fleet.models import Car, CarDocument
from maintenance.models import MaintenanceRequest
from project.http import get_client_ip
from staff.models import Employee

# Tests must not depend on `collectstatic` having produced a manifest.
PLAIN_STATIC = override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
)


@PLAIN_STATIC
class RoleAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        def make_user(username, *groups, **flags):
            user = User.objects.create_user(username=username, password="x", **flags)
            for name in groups:
                user.groups.add(Group.objects.get_or_create(name=name)[0])
            return user

        cls.superuser = make_user("root", is_superuser=True, is_staff=True)
        cls.manager = make_user("manager", "Manager")
        cls.fleet_manager = make_user("fleet", "Fleet Manager")
        cls.driver = make_user("driver", "Driver")
        # Maintenance accounts usually also have is_staff (Django-admin access).
        cls.central = make_user("central", "Central Maintenance Admin", is_staff=True)
        cls.branch = make_user("branch", "Branch Maintenance Manager", is_staff=True)
        cls.plain_staff = make_user("plain_staff", is_staff=True)

        cls.my_car = Car.objects.create(plate_number="DRV-1", brand="Toyota", vehicle_type="Sedan", year=2024, status="available")
        cls.other_car = Car.objects.create(plate_number="OTH-1", brand="Toyota", vehicle_type="Sedan", year=2024, status="available")
        cls.driver_employee = Employee.objects.create(user=cls.driver, first_name="Ali", role="driver")
        cls.other_employee = Employee.objects.create(first_name="Omar", role="staff")
        DriverAssignment.objects.create(driver=cls.driver_employee, car=cls.my_car, start_date=date(2026, 1, 1), active=True)
        cls.document = CarDocument.objects.create(car=cls.other_car, document_type="insurance", number="INS-1")
        cls.maintenance = MaintenanceRequest.objects.create(car=cls.other_car, title="Brakes", description="Brakes need checking")

    def status(self, user, url, method="get"):
        self.client.force_login(user)
        return getattr(self.client, method)(url).status_code

    # --- drivers --------------------------------------------------------

    def test_driver_sees_only_assigned_car(self):
        self.client.force_login(self.driver)
        resp = self.client.get(reverse("fleet:car_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([c.pk for c in resp.context["cars"]], [self.my_car.pk])
        self.assertEqual(self.status(self.driver, reverse("fleet:car_detail", args=[self.my_car.pk])), 200)
        self.assertEqual(self.status(self.driver, reverse("fleet:car_detail", args=[self.other_car.pk])), 404)

    def test_driver_cannot_open_other_cars_documents(self):
        url = reverse("fleet:car_document_detail", args=[self.other_car.pk, self.document.pk])
        self.assertEqual(self.status(self.driver, url), 404)
        self.assertEqual(self.status(self.manager, url), 200)

    def test_driver_cannot_view_maintenance_request(self):
        url = reverse("maintenance:request_detail", args=[self.maintenance.pk])
        self.assertEqual(self.status(self.driver, url), 403)
        self.assertEqual(self.status(self.central, url), 200)
        self.assertEqual(self.status(self.fleet_manager, url), 200)

    # --- fleet write actions ---------------------------------------------

    def test_fleet_writes_require_fleet_manager(self):
        urls = [
            reverse("fleet:car_document_create", args=[self.other_car.pk]),
            reverse("fleet:car_cost_create", args=[self.other_car.pk]),
            reverse("fleet:car_accident_create", args=[self.other_car.pk]),
            reverse("fleet:car_image_upload", args=[self.other_car.pk]),
            reverse("accounts:assignment_list"),
            reverse("accounts:assignment_create"),
            reverse("fuel:upload"),
        ]
        for url in urls:
            with self.subTest(url=url):
                for user in (self.driver, self.central, self.branch, self.plain_staff):
                    self.assertEqual(self.status(user, url), 403, user.username)
                for user in (self.manager, self.fleet_manager, self.superuser):
                    self.assertEqual(self.status(user, url), 200, user.username)

    def test_driver_cannot_delete_documents(self):
        url = reverse("fleet:car_document_delete", args=[self.other_car.pk, self.document.pk])
        self.assertEqual(self.status(self.driver, url, "post"), 403)
        self.assertTrue(CarDocument.objects.filter(pk=self.document.pk).exists())
        self.assertEqual(self.status(self.manager, url, "post"), 302)
        self.assertFalse(CarDocument.objects.filter(pk=self.document.pk).exists())

    # --- reports ------------------------------------------------------------

    def test_fleet_exports_require_fleet_manager(self):
        for name in ("reports:vehicles_qr_pdf", "reports:kpi_pdf", "reports:mileage_monthly"):
            url = reverse(name)
            with self.subTest(url=url):
                self.assertEqual(self.status(self.driver, url), 403)
                self.assertEqual(self.status(self.central, url), 403)

    def test_car_maintenance_report_access(self):
        url = reverse("reports:car_maintenance_report")
        self.assertEqual(self.status(self.driver, url), 403)
        self.assertEqual(self.status(self.branch, url), 403)
        self.assertEqual(self.status(self.central, url), 200)
        self.assertEqual(self.status(self.manager, url), 200)

    # --- HR / staff -----------------------------------------------------------

    def test_is_staff_alone_is_not_hr_admin(self):
        for user in (self.plain_staff, self.central, self.branch, self.driver, self.fleet_manager):
            with self.subTest(user=user.username):
                self.assertEqual(self.status(user, reverse("staff:list")), 403)
                self.assertEqual(self.status(user, reverse("staff:employee_create")), 403)
                self.assertEqual(self.status(user, reverse("staff:leave_admin")), 403)
        self.assertEqual(self.status(self.manager, reverse("staff:list")), 200)
        self.assertEqual(self.status(self.superuser, reverse("staff:employee_create")), 200)

    def test_employee_profile_own_or_hr_only(self):
        own = reverse("staff:profile", args=[self.driver_employee.pk])
        other = reverse("staff:profile", args=[self.other_employee.pk])
        self.assertEqual(self.status(self.driver, own), 200)
        self.assertEqual(self.status(self.driver, other), 403)
        self.assertEqual(self.status(self.manager, other), 200)

    # --- pending requests ----------------------------------------------------

    def test_pending_requests_access(self):
        url = reverse("pending_requests:request_list")
        self.assertEqual(self.status(self.plain_staff, url), 403)
        self.assertEqual(self.status(self.driver, url), 403)
        self.assertEqual(self.status(self.central, url), 200)
        self.assertEqual(self.status(self.fleet_manager, url), 200)

    def test_fleet_manager_group_created_on_migrate(self):
        self.assertTrue(Group.objects.filter(name="Fleet Manager").exists())


@PLAIN_STATIC
class CarListOrderingTests(TestCase):
    def test_car_list_is_ordered(self):
        user = get_user_model().objects.create_superuser(username="root", password="x")
        for plate in ("C-3", "A-1", "B-2"):
            Car.objects.create(plate_number=plate, brand="Toyota", vehicle_type="Sedan", year=2024, status="available")
        self.client.force_login(user)
        resp = self.client.get(reverse("fleet:car_list"))
        self.assertEqual([c.plate_number for c in resp.context["cars"]], ["A-1", "B-2", "C-3"])


class ClientIpTests(TestCase):
    def setUp(self):
        self.rf = RequestFactory()

    def test_ignores_proxy_headers_by_default(self):
        req = self.rf.get("/", REMOTE_ADDR="172.18.0.1", HTTP_CF_CONNECTING_IP="1.2.3.4")
        self.assertEqual(get_client_ip(req), "172.18.0.1")

    @override_settings(TRUST_PROXY_IP_HEADERS=True)
    def test_uses_cloudflare_header_when_trusted(self):
        req = self.rf.get("/", REMOTE_ADDR="172.18.0.1", HTTP_CF_CONNECTING_IP="1.2.3.4")
        self.assertEqual(get_client_ip(req), "1.2.3.4")

    @override_settings(TRUST_PROXY_IP_HEADERS=True)
    def test_falls_back_to_first_forwarded_for(self):
        req = self.rf.get("/", REMOTE_ADDR="172.18.0.1", HTTP_X_FORWARDED_FOR="5.6.7.8, 172.18.0.1")
        self.assertEqual(get_client_ip(req), "5.6.7.8")
