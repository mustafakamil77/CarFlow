from django.contrib.auth.models import AnonymousUser

from accounts.permissions import (
    can_access_pending_requests,
    can_view_car_maintenance_reports,
    has_branch_maintenance_access,
    has_central_maintenance_access,
    is_fleet_manager,
    is_hr_admin,
    is_maintenance_only,
    is_maintenance_staff,
)
from staff.models import Employee


def employee_profile(request):
    if not request.user.is_authenticated:
        return {"employee_profile": None}
    profile = Employee.objects.filter(user=request.user).first()
    return {"employee_profile": profile}


def permission_flags(user):
    """Role flags for a user, computed once per request (the user object is per request)."""
    if user is None:
        user = AnonymousUser()
    flags = getattr(user, "_carflow_flags", None)
    if flags is None:
        flags = {
            "is_fleet_manager": is_fleet_manager(user),
            "is_hr_admin": is_hr_admin(user),
            "is_maintenance_staff": is_maintenance_staff(user),
            "is_maintenance_only": is_maintenance_only(user),
            "has_central_maintenance_access": has_central_maintenance_access(user),
            "has_branch_maintenance_access": has_branch_maintenance_access(user),
            "can_access_pending_requests": can_access_pending_requests(user),
            "can_view_car_maintenance_reports": can_view_car_maintenance_reports(user),
        }
        if user.is_authenticated:
            user._carflow_flags = flags
    return flags


def carflow_permissions(request):
    """Role flags for templates, e.g. {% if carflow_perms.is_fleet_manager %}."""
    return {"carflow_perms": permission_flags(getattr(request, "user", None))}
