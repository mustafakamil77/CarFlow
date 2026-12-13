from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Region
from accounts.testing import with_groups
from fleet.models import Branch, Car
from fleet.services import return_car
from staff.models import Employee

from .models import MaintenanceRequest


class CarStatusTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("admin", "admin@example.com", "password")
        self.client.force_login(self.user)
        self.car = Car.objects.create(plate_number="ABC 1", year=2022, status="available")

    def create(self):
        self.client.post(
            reverse("maintenance:request_create_for_car", args=[self.car.pk]),
            {"car": self.car.pk, "title": "Brakes", "description": "x"},
        )
        return MaintenanceRequest.objects.latest("pk")

    def complete(self, request):
        self.client.post(reverse("maintenance:request_complete", args=[request.pk]), {"completion_comment": ""})

    def edit(self, request, status):
        resp = self.client.post(
            reverse("maintenance:request_edit", args=[request.pk]),
            {"title": "Brakes", "description": "x", "status": status},
        )
        request.refresh_from_db()
        return resp

    def assertCarStatus(self, status):
        self.car.refresh_from_db()
        self.assertEqual(self.car.status, status)

    def test_car_is_released_after_its_last_open_request(self):
        first, second = self.create(), self.create()
        self.complete(first)
        self.assertCarStatus("maintenance")
        self.complete(second)
        self.assertCarStatus("available")

    def test_rejected_request_does_not_hold_the_car(self):
        MaintenanceRequest.objects.create(car=self.car, title="Old", description="x", status="rejected")
        self.complete(self.create())
        self.assertCarStatus("available")

    def test_car_with_a_driver_goes_back_to_assigned(self):
        driver = Employee.objects.create(first_name="Salem", role="driver")
        self.car.assignments.create(driver=driver, start_date=timezone.now(), start_odometer=0)
        Car.objects.filter(pk=self.car.pk).update(status="assigned")
        first, second = self.create(), self.create()
        self.complete(first)
        self.client.post(reverse("maintenance:request_delete", args=[second.pk]))
        self.assertCarStatus("assigned")

    def test_returned_car_ignores_rejected_requests(self):
        driver = Employee.objects.create(first_name="Salem", role="driver")
        self.car.assignments.create(driver=driver, start_date=timezone.now(), start_odometer=0)
        MaintenanceRequest.objects.create(car=self.car, title="Old", description="x", status="rejected")
        return_car(car=self.car, end_odometer=5)
        self.assertCarStatus("available")

    def test_status_changed_on_the_edit_page(self):
        request = self.create()
        self.edit(request, "completed")
        self.assertIsNotNone(request.completed_at)
        self.assertCarStatus("available")
        self.edit(request, "in_progress")
        self.assertIsNone(request.completed_at)
        self.assertCarStatus("maintenance")
        self.edit(request, "rejected")
        self.assertEqual(request.rejected_by, self.user)
        self.assertCarStatus("available")

    def test_edit_outside_the_users_scope_saves_nothing(self):
        request = self.create()
        branch_user = get_user_model().objects.create_user("branch")
        self.client.force_login(with_groups(branch_user, "Branch Maintenance Manager"))
        self.assertEqual(self.edit(request, "completed").status_code, 403)
        self.assertEqual(request.status, "new")

    def test_region_filters(self):
        region = Region.objects.create(name="الرياض", code="RUH")
        Car.objects.filter(pk=self.car.pk).update(region=region)
        request = self.create()
        other = Car.objects.create(plate_number="XYZ 9", year=2022)
        MaintenanceRequest.objects.create(car=other, title="Other", description="x")
        for params in ({"region": region.pk}, {"q": "الرياض"}):
            with self.subTest(params):
                resp = self.client.get(reverse("maintenance:request_list"), params)
                self.assertEqual([r.pk for r in resp.context["object_list"]], [request.pk])
        resp = self.client.get(reverse("pending_requests:request_list"), {"region": region.pk})
        self.assertEqual(resp.status_code, 200)

    def test_release_stuck_cars_changes_only_the_given_cars(self):
        Car.objects.filter(pk=self.car.pk).update(status="maintenance")
        out = StringIO()
        call_command("release_stuck_cars", stdout=out)
        self.assertIn("ABC 1", out.getvalue())
        self.assertCarStatus("maintenance")
        with self.assertRaises(CommandError):
            call_command("release_stuck_cars", "--apply", str(self.car.pk + 1), stdout=out)
        call_command("release_stuck_cars", "--apply", str(self.car.pk), stdout=out)
        self.assertCarStatus("available")


class MaintenanceMenuTests(TestCase):
    def menu(self, *groups):
        user = get_user_model().objects.create_user("-".join(groups))
        self.client.force_login(with_groups(user, *groups))
        context = self.client.get(reverse("home")).context
        for item in (*context["nav_sidebar"], *context["nav_field_apps"]):
            self.assertEqual(self.client.get(item["url"], follow=True).status_code, 200, item["key"])
        return {item["key"] for item in (*context["nav_sidebar"], *context["nav_field_apps"])}

    def test_maintenance_manager_gets_a_short_menu(self):
        for groups in (["Central Maintenance Admin"], ["Maintenance Manager", "Branch Maintenance Manager"]):
            with self.subTest(groups):
                keys = self.menu(*groups)
                self.assertFalse(keys & {"branches", "fuel", "reports", "mobile_branch"})
                self.assertLessEqual({"maintenance", "pending", "car_maintenance_report", "mobile_central"}, keys)
                self.assertEqual("branch_maintenance" in keys, len(groups) > 1)

    def test_branch_manager_keeps_the_branch_app(self):
        Branch.objects.create(name="Olaya")
        keys = self.menu("Branch Maintenance Manager")
        self.assertLessEqual({"branch_maintenance", "mobile_branch"}, keys)
        self.assertFalse(keys & {"maintenance", "mobile_central", "fuel"})

    def test_fleet_manager_keeps_the_full_menu(self):
        keys = self.menu("Maintenance Manager", "Manager")
        self.assertLessEqual({"branches", "fuel", "reports", "mobile_branch", "mobile_central"}, keys)
