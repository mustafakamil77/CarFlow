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

from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.auth.models import Group
from django.http import HttpResponseForbidden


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


def ensure_role_groups():
    for name in [
        "Admin",
        "Manager",
        "Driver",
        "Maintenance Technician",
        "Maintenance Manager",
        "Branch Maintenance Manager",
        "Central Maintenance Admin",
    ]:
        Group.objects.get_or_create(name=name)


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
    """Replaces StaffRequiredMixin in pending_requests so that dedicated
    maintenance users can access the pending queue even if they don't have
    the is_staff flag (as long as they belong to one of our maintenance
    groups)."""

    def test_func(self):
        user = self.request.user
        if not user.is_authenticated:
            return False
        if getattr(user, "is_staff", False) or getattr(user, "is_superuser", False):
            return True
        return is_maintenance_staff(user)
