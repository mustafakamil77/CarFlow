from datetime import datetime

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from fleet.models import Branch, Car
from staff.models import Employee
from .models import MaintenanceActionAudit, MaintenanceRequest


class MaintenanceTimestampsEditTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="maint_staff", password="x")
        g, _ = Group.objects.get_or_create(name="Maintenance Technician")
        self.user.groups.add(g)

        self.car = Car.objects.create(
            plate_number="TS-1",
            brand="Test",
            vehicle_type="Sedan",
            year=2025,
            vin="",
            status="available",
            qr_enabled=True,
        )
        self.req = MaintenanceRequest.objects.create(
            car=self.car,
            branch=None,
            title="Req",
            description="Some description long enough.",
            created_by=self.user,
            status="new",
            odometer=0,
        )

    def test_can_edit_created_at(self):
        self.client.force_login(self.user)
        url = reverse("maintenance:request_edit", kwargs={"pk": self.req.pk})
        dt = timezone.make_aware(datetime(2026, 6, 15, 14, 43), timezone.get_current_timezone())
        resp = self.client.post(
            url,
            data={
                "title": "Req",
                "status": "new",
                "description": "Some description long enough.",
                "created_at": dt.astimezone(timezone.get_current_timezone()).strftime("%Y-%m-%dT%H:%M"),
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.req.refresh_from_db()
        self.assertEqual(self.req.created_at.replace(second=0, microsecond=0), dt)

    def test_can_edit_completed_at(self):
        self.client.force_login(self.user)
        url = reverse("maintenance:request_complete", kwargs={"pk": self.req.pk})
        dt = timezone.make_aware(datetime(2026, 6, 15, 14, 43), timezone.get_current_timezone())
        resp = self.client.post(
            url,
            data={
                "completion_comment": "done",
                "completed_at": dt.astimezone(timezone.get_current_timezone()).strftime("%Y-%m-%dT%H:%M"),
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, "completed")
        self.assertEqual(self.req.completed_at.replace(second=0, microsecond=0), dt)

    def test_days_in_maintenance_uses_completed_at_not_updated_at(self):
        created_dt = timezone.make_aware(datetime(2026, 6, 1, 8, 0), timezone.get_current_timezone())
        completed_dt = timezone.make_aware(datetime(2026, 6, 15, 14, 43), timezone.get_current_timezone())
        MaintenanceRequest.objects.filter(pk=self.req.pk).update(
            created_at=created_dt,
            completed_at=completed_dt,
            status="completed",
        )
        self.req.refresh_from_db()
        self.assertEqual(self.req.get_days_in_maintenance(), 15)


class MobileCentralMaintenanceFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.central_user = User.objects.create_user(username="central_admin", password="x")
        cls.branch_user = User.objects.create_user(username="branch_admin", password="x")
        cls.other_user = User.objects.create_user(username="normal", password="x")

        cls.mgr_group, _ = Group.objects.get_or_create(name="Maintenance Manager")
        cls.central_user.groups.add(cls.mgr_group)

        cls.branch_mgr_group, _ = Group.objects.get_or_create(name="Branch Maintenance Manager")
        cls.branch_user.groups.add(cls.branch_mgr_group)

        cls.car = Car.objects.create(
            plate_number="MOB-CEN-1",
            brand="Toyota",
            vehicle_type="Sedan",
            year=2024,
            vin="VINCENTRAL0001",
            status="available",
            qr_enabled=True,
        )

        cls.branch = Branch.objects.create(
            name="Test Branch",
            legal_name="Test Branch LLC",
            is_active=True,
            qr_enabled=True,
        )

        cls.employee_profile, _ = Employee.objects.get_or_create(
            user=cls.branch_user,
            defaults={"first_name": "Branch", "last_name": "Officer", "role": "manager"},
        )
        cls.branch.manager = cls.employee_profile
        cls.branch.save(update_fields=["manager"])

        cls.new_request = MaintenanceRequest.objects.create(
            car=cls.car,
            branch=None,
            title="بطارية ضعيفة",
            description="السيارة لا تقلع صباحاً. بطارية ضعيفة.",
            created_by=cls.other_user,
            status="new",
            odometer=42000,
        )
        cls.active_request = MaintenanceRequest.objects.create(
            car=cls.car,
            branch=None,
            title="تغيير زيت",
            description="تغيير الزيت والفلتر.",
            created_by=cls.other_user,
            status="approved",
            odometer=42100,
        )
        cls.completed_request = MaintenanceRequest.objects.create(
            car=cls.car,
            branch=None,
            title="تصليح ضباب",
            description="تم استبدال مصابيح الضباب.",
            created_by=cls.other_user,
            status="completed",
            odometer=41500,
        )

    def test_central_page_renders_for_authorized_user(self):
        self.client.force_login(self.central_user)
        resp = self.client.get(reverse("maintenance:mobile_central"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "id=\"feedList\"")
        self.assertContains(resp, "data-tab-btn=\"incoming\"")
        self.assertContains(resp, '/api/mobile/maintenance/feed/')
        self.assertContains(resp, "مسؤول الصيانة")

    def test_central_page_requires_login(self):
        resp = self.client.get(reverse("maintenance:mobile_central"))
        self.assertEqual(resp.status_code, 302)

    def test_feed_api_returns_incoming_tab_for_central_admin(self):
        self.client.force_login(self.central_user)
        url = reverse("maintenance:mobile_feed")
        resp = self.client.get(f"{url}?scope=central&tab=incoming&page=1")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        ids = [it["id"] for it in data["items"]]
        self.assertIn(self.new_request.pk, ids)
        self.assertNotIn(self.active_request.pk, ids)
        self.assertNotIn(self.completed_request.pk, ids)

    def test_feed_api_returns_active_tab_with_approved_request(self):
        self.client.force_login(self.central_user)
        url = reverse("maintenance:mobile_feed")
        resp = self.client.get(f"{url}?scope=central&tab=active&page=1")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        ids = [it["id"] for it in data["items"]]
        self.assertIn(self.active_request.pk, ids)

    def test_unauthorized_user_gets_empty_feed(self):
        self.client.force_login(self.other_user)
        url = reverse("maintenance:mobile_feed")
        resp = self.client.get(f"{url}?scope=central&tab=incoming&page=1")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["items"], [])

    def test_approve_action_transitions_and_creates_audit(self):
        self.client.force_login(self.central_user)
        url = reverse("maintenance:mobile_action", kwargs={"pk": self.new_request.pk, "action": "approve"})
        resp = self.client.post(
            url,
            data={"scope": "central"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertTrue(payload["ok"])
        self.new_request.refresh_from_db()
        self.assertEqual(self.new_request.status, "in_progress")
        self.assertEqual(self.new_request.approved_by_id, self.central_user.pk)
        self.assertIsNotNone(self.new_request.approved_at)
        audit = MaintenanceActionAudit.objects.filter(request=self.new_request, action="approve").first()
        self.assertIsNotNone(audit)
        self.assertEqual(audit.previous_status, "new")
        self.assertEqual(audit.new_status, "in_progress")
        self.assertEqual(audit.performed_by_id, self.central_user.pk)

    def test_reject_action_reason_is_optional_and_links_to_pending_report(self):
        from pending_requests.models import PendingMaintenanceReport
        self.client.force_login(self.central_user)
        pending = PendingMaintenanceReport.objects.create(
            car=self.car,
            branch=None,
            title="طلب مرتبط لاختبار الربط",
            description="وصف طلب مرتبط مع سيارة من الاختبار.",
            status="pending",
        )
        req = MaintenanceRequest.objects.create(
            car=self.car,
            branch=None,
            title="طلب للتجربة",
            description="طلب للتجربة من الرفض.",
            created_by=self.other_user,
            status="new",
            odometer=0,
            pending_maintenance_report=pending,
        )
        url = reverse("maintenance:mobile_action", kwargs={"pk": req.pk, "action": "reject"})
        # reason is optional now: request should succeed even with empty reason.
        resp = self.client.post(url, data={"scope": "central"}, content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertTrue(payload["ok"])
        req.refresh_from_db()
        self.assertEqual(req.status, "rejected")
        self.assertEqual(req.rejected_by_id, self.central_user.pk)
        self.assertIsNotNone(req.rejected_at)
        # Pending report should also be moved to rejected
        pending.refresh_from_db()
        self.assertEqual(pending.status, "rejected")
        self.assertEqual(pending.rejected_by_id, self.central_user.pk)

        audit = MaintenanceActionAudit.objects.filter(request=req, action="reject").first()
        self.assertIsNotNone(audit)
        self.assertEqual(audit.new_status, "rejected")

    def test_approve_action_updates_linked_pending_report_and_moves_to_active(self):
        from pending_requests.models import PendingMaintenanceReport
        self.client.force_login(self.central_user)
        pending = PendingMaintenanceReport.objects.create(
            car=self.car,
            branch=None,
            title="طلب معلقة للسيارة لمركز الصيانة",
            description="مطلوب فحص المحرك.",
            status="pending",
        )
        req = MaintenanceRequest.objects.create(
            car=self.car,
            branch=None,
            title="طلب صيانة محرك",
            description="فحص واصلاح المحرك.",
            created_by=self.other_user,
            status="new",
            odometer=0,
            pending_maintenance_report=pending,
        )
        url = reverse("maintenance:mobile_action", kwargs={"pk": req.pk, "action": "approve"})
        resp = self.client.post(url, data={"scope": "central"}, content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["ok"])
        req.refresh_from_db()
        self.assertEqual(req.status, "in_progress")
        # Active tab should contain this request now
        feed_url = reverse("maintenance:mobile_feed")
        active = self.client.get(f"{feed_url}?scope=central&tab=active&page=1").json()
        active_ids = [it["id"] for it in active["items"]]
        self.assertIn(req.pk, active_ids)
        # Linked pending report should be marked approved.
        pending.refresh_from_db()
        self.assertEqual(pending.status, "approved")
        self.assertEqual(pending.approved_by_id, self.central_user.pk)
        self.assertIsNotNone(pending.approved_at)

    def test_scope_separation_central_only_cars_branch_only_branches(self):
        # Central feed returns only car requests (car__isnull=False).
        self.client.force_login(self.central_user)
        br_req = MaintenanceRequest.objects.create(
            car=None,
            branch=self.branch,
            title="مكيف الفرع",
            description="مكيف مكسور.",
            created_by=self.other_user,
            status="new",
            odometer=0,
        )
        feed_url = reverse("maintenance:mobile_feed")
        central = self.client.get(f"{feed_url}?scope=central&tab=incoming&page=1").json()
        central_ids = [it["id"] for it in central["items"]]
        self.assertIn(self.new_request.pk, central_ids)
        self.assertNotIn(br_req.pk, central_ids)

        # Branch mobile page returns only branch requests.
        # Also create a second branch request "other" the user doesn't manage.
        other_branch = Branch.objects.create(name="X Other 2", legal_name="X LLC 2", is_active=True, qr_enabled=True)
        other_br_req = MaintenanceRequest.objects.create(
            car=None,
            branch=other_branch,
            title="طلب فرع آخر",
            description="غير مدار.",
            created_by=self.other_user,
            status="new",
            odometer=0,
        )
        self.client.force_login(self.branch_user)
        branch_resp = self.client.get(f"{feed_url}?scope=branch&tab=incoming&page=1").json()
        branch_ids = [it["id"] for it in branch_resp["items"]]
        self.assertIn(br_req.pk, branch_ids)
        self.assertNotIn(other_br_req.pk, branch_ids)
        self.assertNotIn(self.new_request.pk, branch_ids)

    def test_feed_returns_counts_for_realtime_sync(self):
        self.client.force_login(self.central_user)
        url = reverse("maintenance:mobile_feed")
        data = self.client.get(f"{url}?scope=central&tab=incoming&page=1&counts_only=1").json()
        self.assertTrue(data["ok"])
        self.assertIn("incoming_count", data)
        self.assertIn("active_count", data)
        self.assertIn("completed_count", data)
        self.assertGreaterEqual(data["incoming_count"], 1)
        self.assertGreaterEqual(data["active_count"], 1)
        self.assertGreaterEqual(data["completed_count"], 1)

    def test_complete_action_saves_comment_and_updates_status(self):
        self.client.force_login(self.central_user)
        url = reverse("maintenance:mobile_action", kwargs={"pk": self.active_request.pk, "action": "complete"})
        resp = self.client.post(
            url,
            data={"scope": "central", "comment": "تم تغيير الزيت والفلتر بنجاح، وضبط ضغط الإطارات."},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertTrue(payload["ok"])
        self.active_request.refresh_from_db()
        self.assertEqual(self.active_request.status, "completed")
        self.assertIn("تغيير الزيت", self.active_request.completion_comment)
        self.assertIsNotNone(self.active_request.completed_at)
        audit = MaintenanceActionAudit.objects.filter(request=self.active_request, action="complete").first()
        self.assertIsNotNone(audit)
        self.assertEqual(audit.previous_status, "approved")
        self.assertEqual(audit.new_status, "completed")

    def test_branch_mobile_page_limits_scope_to_managed_branch(self):
        branch_request = MaintenanceRequest.objects.create(
            car=None,
            branch=self.branch,
            title="مكيف الفرع",
            description="لا يبرد التكييف في الصالة الأمامية.",
            created_by=self.other_user,
            status="new",
            odometer=0,
        )
        MaintenanceRequest.objects.create(
            car=None,
            branch=Branch.objects.create(name="Other", legal_name="Other LLC", is_active=True, qr_enabled=True),
            title="طلب فرع آخر",
            description="هذا الطلب لفرع آخر غير مدار.",
            created_by=self.other_user,
            status="new",
            odometer=0,
        )
        self.client.force_login(self.branch_user)
        resp = self.client.get(reverse("maintenance:mobile_branch"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "مسؤول صيانة الفرع")

        url = reverse("maintenance:mobile_feed")
        feed = self.client.get(f"{url}?scope=branch&tab=incoming&page=1").json()
        ids = [it["id"] for it in feed["items"]]
        self.assertIn(branch_request.pk, ids)
        self.assertEqual(len(ids), 1)


class StrictScopeIsolationTests(TestCase):
    """Verify scoped-only users (Central-Only / Branch-Only) cannot cross
    into the opposite scope at the view or object level."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        # Ensure groups exist (mirrors ensure_role_groups without AppConfig).
        for g_name in [
            "Admin", "Manager", "Maintenance Technician", "Maintenance Manager",
            "Fleet Manager", "Central Maintenance Admin", "Branch Maintenance Manager",
        ]:
            Group.objects.get_or_create(name=g_name)

        # Central-only scoped user
        cls.central_only_user = User.objects.create_user(
            username="scoped_central", password="x"
        )
        cls.central_only_user.groups.add(Group.objects.get(name="Central Maintenance Admin"))
        cls.central_only_user.is_staff = True
        cls.central_only_user.is_active = True
        cls.central_only_user.save()

        # Branch-only scoped user
        cls.branch_only_user = User.objects.create_user(
            username="scoped_branch", password="x"
        )
        cls.branch_only_user.groups.add(Group.objects.get(name="Branch Maintenance Manager"))
        cls.branch_only_user.is_staff = True
        cls.branch_only_user.is_active = True
        cls.branch_only_user.save()

        # Unscoped admin (has Admin group, should see everything)
        cls.admin_user = User.objects.create_user(username="scoped_admin", password="x")
        cls.admin_user.groups.add(Group.objects.get(name="Admin"))
        cls.admin_user.is_staff = True
        cls.admin_user.is_active = True
        cls.admin_user.save()

        cls.car = Car.objects.create(
            plate_number="SCOPE-CAR",
            brand="Toyota",
            vehicle_type="Sedan",
            year=2020,
            vin="",
            status="available",
            qr_enabled=True,
        )
        cls.branch = Branch.objects.create(
            name="Scope Branch",
            legal_name="Scope Branch LLC",
            is_active=True,
            qr_enabled=True,
        )
        cls.car_request = MaintenanceRequest.objects.create(
            car=cls.car,
            branch=None,
            title="طلب صيانة سيارة",
            description="تغيير زيت المحرك والفلتر.",
            created_by=cls.admin_user,
            status="new",
            odometer=0,
        )
        cls.branch_request = MaintenanceRequest.objects.create(
            car=None,
            branch=cls.branch,
            title="صيانة تكييف الفرع",
            description="صيانة دورية لوحدات التكييف بالفرع.",
            created_by=cls.admin_user,
            status="new",
            odometer=0,
        )

    # --- Scope-denied list pages --------------------------------------------
    def test_branch_only_blocked_from_central_car_list(self):
        self.client.force_login(self.branch_only_user)
        url = reverse("maintenance:request_list")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 403)

    def test_central_only_blocked_from_branch_list(self):
        self.client.force_login(self.central_only_user)
        url = reverse("maintenance:branch_request_list")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 403)

    # --- Scope-denied mobile landing pages ----------------------------------
    def test_branch_only_blocked_from_mobile_central(self):
        self.client.force_login(self.branch_only_user)
        resp = self.client.get(reverse("maintenance:mobile_central"))
        self.assertEqual(resp.status_code, 403)

    def test_central_only_blocked_from_mobile_branch(self):
        self.client.force_login(self.central_only_user)
        resp = self.client.get(reverse("maintenance:mobile_branch"))
        self.assertEqual(resp.status_code, 403)

    # --- Scope-denied object-level edits (PK probing) -----------------------
    def test_branch_only_cannot_edit_central_car_request(self):
        self.client.force_login(self.branch_only_user)
        url = reverse("maintenance:request_edit", kwargs={"pk": self.car_request.pk})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 403)

    def test_central_only_cannot_edit_branch_request(self):
        self.client.force_login(self.central_only_user)
        url = reverse("maintenance:request_edit", kwargs={"pk": self.branch_request.pk})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 403)

    def test_branch_only_cannot_delete_central_car_request(self):
        self.client.force_login(self.branch_only_user)
        url = reverse("maintenance:request_delete", kwargs={"pk": self.car_request.pk})
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(MaintenanceRequest.objects.filter(pk=self.car_request.pk).exists())

    def test_central_only_cannot_delete_branch_request(self):
        self.client.force_login(self.central_only_user)
        url = reverse("maintenance:request_delete", kwargs={"pk": self.branch_request.pk})
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(MaintenanceRequest.objects.filter(pk=self.branch_request.pk).exists())

    # --- Detail view access (also scope checked) ----------------------------
    def test_branch_only_cannot_view_central_request_detail(self):
        self.client.force_login(self.branch_only_user)
        url = reverse("maintenance:request_detail", kwargs={"pk": self.car_request.pk})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 403)

    def test_central_only_cannot_view_branch_request_detail(self):
        self.client.force_login(self.central_only_user)
        url = reverse("maintenance:request_detail", kwargs={"pk": self.branch_request.pk})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 403)

    # --- Create attempts: branch-only cannot create for cars ----------------
    def test_branch_only_blocked_from_create_car_maintenance_page(self):
        self.client.force_login(self.branch_only_user)
        url = reverse("maintenance:request_create_for_car", kwargs={"car_pk": self.car.pk})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 403)

    # --- Verify permission primitives behave as expected --------------------
    def test_scope_helpers_report_correct_values(self):
        from accounts.permissions import (
            _user_group_names,
            is_maintenance_staff,
            has_central_maintenance_access,
            has_branch_maintenance_access,
            is_central_only_scope,
            is_branch_only_scope,
        )
        # Invalidate cache
        for u in (self.central_only_user, self.branch_only_user, self.admin_user):
            try:
                delattr(u, "_carflow_group_names")
            except AttributeError:
                pass

        central_groups = _user_group_names(self.central_only_user)
        branch_groups = _user_group_names(self.branch_only_user)
        admin_groups = _user_group_names(self.admin_user)
        self.assertIn("Central Maintenance Admin", central_groups)
        self.assertIn("Branch Maintenance Manager", branch_groups)
        self.assertIn("Admin", admin_groups)

        self.assertTrue(is_maintenance_staff(self.central_only_user))
        self.assertTrue(is_maintenance_staff(self.branch_only_user))
        self.assertTrue(is_maintenance_staff(self.admin_user))

        self.assertTrue(has_central_maintenance_access(self.central_only_user))
        self.assertFalse(has_branch_maintenance_access(self.central_only_user))

        self.assertFalse(has_central_maintenance_access(self.branch_only_user))
        self.assertTrue(has_branch_maintenance_access(self.branch_only_user))

        self.assertTrue(has_central_maintenance_access(self.admin_user))
        self.assertTrue(has_branch_maintenance_access(self.admin_user))

        self.assertTrue(is_central_only_scope(self.central_only_user))
        self.assertFalse(is_central_only_scope(self.branch_only_user))
        self.assertFalse(is_central_only_scope(self.admin_user))

        self.assertTrue(is_branch_only_scope(self.branch_only_user))
        self.assertFalse(is_branch_only_scope(self.central_only_user))
        self.assertFalse(is_branch_only_scope(self.admin_user))

    # --- Allowed: same-scope access works -----------------------------------
    def test_central_only_can_access_central_list(self):
        self.client.force_login(self.central_only_user)
        resp = self.client.get(reverse("maintenance:request_list"))
        self.assertEqual(resp.status_code, 200)

    def test_branch_only_can_access_branch_list(self):
        self.client.force_login(self.branch_only_user)
        resp = self.client.get(reverse("maintenance:branch_request_list"))
        self.assertEqual(resp.status_code, 200)

    # --- Allowed: admin can cross both scopes (backwards compat) ------------
    def test_admin_can_access_central_list(self):
        self.client.force_login(self.admin_user)
        resp = self.client.get(reverse("maintenance:request_list"))
        self.assertEqual(resp.status_code, 200)

    def test_admin_can_access_branch_list(self):
        self.client.force_login(self.admin_user)
        resp = self.client.get(reverse("maintenance:branch_request_list"))
        self.assertEqual(resp.status_code, 200)

    def test_admin_can_access_mobile_central(self):
        self.client.force_login(self.admin_user)
        resp = self.client.get(reverse("maintenance:mobile_central"))
        self.assertEqual(resp.status_code, 200)

    def test_admin_can_access_mobile_branch(self):
        self.client.force_login(self.admin_user)
        resp = self.client.get(reverse("maintenance:mobile_branch"))
        self.assertEqual(resp.status_code, 200)
