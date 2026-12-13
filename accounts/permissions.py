"""Centralized role helpers and permission mixins for CarFlow RBAC.

Roles / Groups recognized in this project:
    - Admin / Manager: Full system access.
    - Central Maintenance Admin: Full access to CAR maintenance only
      (global mobile central, request list, reports, editing/deleting
      car-related requests).
    - Branch Maintenance Manager: Full access to BRANCH maintenance only
      (global mobile branch, branch-request list, editing/deleting
      branch-related requests). Also limited, through the querysets, to
      the branches managed by the linked Employee profile when present.
    - Maintenance Technician / Maintenance Manager: Legacy groups that
      historically had access to both car and branch maintenance screens.
"""

from functools import wraps

from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseForbidden


ROLE_GROUPS = [
    "Admin",
    "Manager",
    "Fleet Manager",
    "Driver",
    "Maintenance Technician",
    "Maintenance Manager",
    "Branch Maintenance Manager",
    "Central Maintenance Admin",
]

# Fleet managers: cars, branches, documents, accidents, costs, assignments,
# fuel import and fleet-wide exports.
FLEET_MANAGER_GROUPS = {"Admin", "Manager", "Fleet Manager"}

# HR admins: employees, licenses and leave approvals.
HR_ADMIN_GROUPS = {"Admin", "Manager"}

DRIVER_GROUP = "Driver"

CENTRAL_MAINT_GROUPS = {
    "Admin",
    "Manager",
    "Maintenance Manager",
    "Maintenance Technician",
    "Central Maintenance Admin",
}

BRANCH_MAINT_GROUPS = {
    "Admin",
    "Manager",
    "Maintenance Manager",
    "Maintenance Technician",
    "Branch Maintenance Manager",
}

MAINT_STAFF_GROUPS = CENTRAL_MAINT_GROUPS | BRANCH_MAINT_GROUPS

CENTRAL_MAINT_SCOPE_GROUP = "Central Maintenance Admin"
BRANCH_MAINT_SCOPE_GROUP = "Branch Maintenance Manager"


def _user_group_names(user):
    if not user or not user.is_authenticated:
        return frozenset()
    if not hasattr(user, "_carflow_group_names"):
        names = frozenset(
            user.groups.values_list("name", flat=True).iterator()
        )
        user._carflow_group_names = names
    return user._carflow_group_names


def is_system_admin(user):
    """True only for superusers. is_staff alone does NOT grant admin
    privileges — this prevents accidental cross-scope access for scoped
    accounts that happen to have is_staff=True for Django-admin access."""
    if not user or not user.is_authenticated:
        return False
    return bool(getattr(user, "is_superuser", False))


def is_maintenance_staff(user):
    if not user or not user.is_authenticated:
        return False
    if is_system_admin(user):
        return True
    groups = _user_group_names(user)
    return bool(groups & MAINT_STAFF_GROUPS)


def has_central_maintenance_access(user):
    """True if user is allowed to see/act on CAR maintenance requests."""
    if not user or not user.is_authenticated:
        return False
    if is_system_admin(user):
        return True
    groups = _user_group_names(user)
    return bool(groups & CENTRAL_MAINT_GROUPS)


def has_branch_maintenance_access(user):
    """True if user is allowed to see/act on BRANCH maintenance requests."""
    if not user or not user.is_authenticated:
        return False
    if is_system_admin(user):
        return True
    groups = _user_group_names(user)
    return bool(groups & BRANCH_MAINT_GROUPS)


def is_central_only_scope(user):
    """True if the user is *only* allowed for the central car scope and
    must be blocked from branch-only screens."""
    if not user or not user.is_authenticated:
        return False
    if is_system_admin(user):
        return False
    groups = _user_group_names(user)
    has_central = bool(groups & {CENTRAL_MAINT_SCOPE_GROUP})
    has_branch = bool(groups & {BRANCH_MAINT_SCOPE_GROUP})
    has_other = bool(groups & (CENTRAL_MAINT_GROUPS - {CENTRAL_MAINT_SCOPE_GROUP}))
    return has_central and not has_branch and not has_other


def is_branch_only_scope(user):
    """True if the user is *only* allowed for the branch scope and must
    be blocked from central-only screens."""
    if not user or not user.is_authenticated:
        return False
    if is_system_admin(user):
        return False
    groups = _user_group_names(user)
    has_branch = bool(groups & {BRANCH_MAINT_SCOPE_GROUP})
    has_central = bool(groups & {CENTRAL_MAINT_SCOPE_GROUP})
    has_other = bool(groups & (BRANCH_MAINT_GROUPS - {BRANCH_MAINT_SCOPE_GROUP}))
    return has_branch and not has_central and not has_other


def managed_branch_ids(user):
    """Branch ids a branch-scoped user is responsible for: the branches
    their Employee profile manages, else the active branches of their
    department. Empty when there is no profile (no branch restriction)."""
    if not user or not user.is_authenticated:
        return set()
    profile = getattr(user, "employee_profile", None)
    if profile:
        if profile.managed_branches.exists():
            return set(profile.managed_branches.values_list("id", flat=True))
        if profile.department:
            from fleet.models import Branch

            return set(
                Branch.objects.filter(is_active=True, department=profile.department).values_list("id", flat=True)
            )
    return set()


def is_fleet_manager(user):
    if is_system_admin(user):
        return True
    return bool(_user_group_names(user) & FLEET_MANAGER_GROUPS)


def is_maintenance_only(user):
    """Maintenance staff without a fleet manager role: they get a short menu."""
    return is_maintenance_staff(user) and not is_fleet_manager(user)


def is_hr_admin(user):
    if is_system_admin(user):
        return True
    return bool(_user_group_names(user) & HR_ADMIN_GROUPS)


def is_driver_only(user):
    """True for drivers who must only see the cars assigned to them."""
    if not user or not user.is_authenticated:
        return False
    return DRIVER_GROUP in _user_group_names(user) and not is_fleet_manager(user)


def can_view_car_maintenance_reports(user):
    if is_fleet_manager(user):
        return True
    return has_central_maintenance_access(user) and not is_branch_only_scope(user)


def can_view_maintenance_request(user):
    return is_maintenance_staff(user) or is_fleet_manager(user)


def can_access_pending_requests(user):
    return is_maintenance_staff(user) or is_fleet_manager(user)


def visible_cars(user, queryset=None):
    """Restrict a Car queryset to what the user may see (drivers: their
    actively assigned cars only)."""
    from fleet.models import Car

    qs = Car.objects.all() if queryset is None else queryset
    if is_driver_only(user):
        from fleet.models import CarAssignment

        car_ids = CarAssignment.objects.filter(driver__user=user, end_date__isnull=True).values("car_id")
        qs = qs.filter(id__in=car_ids)
    return qs


def ensure_role_groups():
    for name in ROLE_GROUPS:
        Group.objects.get_or_create(name=name)


def require(test):
    """Function-view decorator: 403 for logged-in users failing `test`.
    (Anonymous users are already redirected by LoginRequiredMiddleware.)"""

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not test(request.user):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


# --- Mixins -----------------------------------------------------------------

class MaintenanceStaffRequiredMixin(UserPassesTestMixin):
    """Succeeds for anyone with maintenance access (legacy or new groups)."""

    def test_func(self):
        return is_maintenance_staff(self.request.user)


class CentralMaintenanceAccessMixin(UserPassesTestMixin):
    """Blocks users who are *only* branch-scoped from car maintenance views."""

    def test_func(self):
        user = self.request.user
        if is_branch_only_scope(user):
            return False
        return is_maintenance_staff(user)

    def handle_no_permission(self):
        return HttpResponseForbidden("Access denied: this area is for central car maintenance.")


class BranchMaintenanceAccessMixin(UserPassesTestMixin):
    """Blocks users who are *only* central-scoped from branch maintenance views."""

    def test_func(self):
        user = self.request.user
        if is_central_only_scope(user):
            return False
        return is_maintenance_staff(user)

    def handle_no_permission(self):
        return HttpResponseForbidden("Access denied: this area is for branch maintenance.")


class PendingStaffAccessMixin(UserPassesTestMixin):
    """Access to the pending (QR-submitted) requests queue. is_staff alone
    does not grant access: it only means Django-admin login."""

    def test_func(self):
        return can_access_pending_requests(self.request.user)


class FleetManagerRequiredMixin(UserPassesTestMixin):
    def test_func(self):
        return is_fleet_manager(self.request.user)


class MaintenanceRequestViewAccessMixin(UserPassesTestMixin):
    def test_func(self):
        return can_view_maintenance_request(self.request.user)


class CarMaintenanceReportAccessMixin(UserPassesTestMixin):
    def test_func(self):
        return can_view_car_maintenance_reports(self.request.user)
