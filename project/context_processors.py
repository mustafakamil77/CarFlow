from accounts.permissions import (
    can_access_pending_requests,
    can_view_car_maintenance_reports,
    is_fleet_manager,
    is_hr_admin,
    is_maintenance_staff,
)
from staff.models import Employee


def employee_profile(request):
    if not request.user.is_authenticated:
        return {"employee_profile": None}
    profile = Employee.objects.filter(user=request.user).first()
    return {"employee_profile": profile}


def carflow_permissions(request):
    """Role flags for templates, e.g. {% if carflow_perms.is_fleet_manager %}."""
    user = getattr(request, "user", None)
    return {
        "carflow_perms": {
            "is_fleet_manager": is_fleet_manager(user),
            "is_hr_admin": is_hr_admin(user),
            "is_maintenance_staff": is_maintenance_staff(user),
            "can_access_pending_requests": can_access_pending_requests(user),
            "can_view_car_maintenance_reports": can_view_car_maintenance_reports(user),
        }
    }
