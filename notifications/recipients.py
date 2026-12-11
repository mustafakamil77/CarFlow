"""Who is notified about what.

- New CAR maintenance request / QR report  -> central maintenance staff.
- New BRANCH maintenance request / QR report -> Branch Maintenance Managers
  responsible for that branch (see ``managed_branch_ids``), plus the legacy
  maintenance groups that cover both scopes.
- Completed maintenance -> fleet managers (Admin, Manager, Fleet Manager).
"""

from django.contrib.auth import get_user_model

from accounts.permissions import (
    BRANCH_MAINT_SCOPE_GROUP,
    FLEET_MANAGER_GROUPS,
    managed_branch_ids,
)

LEGACY_MAINT_GROUPS = {"Maintenance Manager", "Maintenance Technician"}
CENTRAL_NOTIFY_GROUPS = {"Central Maintenance Admin"} | LEGACY_MAINT_GROUPS
BRANCH_NOTIFY_GROUPS = {BRANCH_MAINT_SCOPE_GROUP} | LEGACY_MAINT_GROUPS


def _active_users_in(groups):
    return (
        get_user_model()
        .objects.filter(is_active=True, groups__name__in=groups)
        .distinct()
        .prefetch_related("groups")
    )


def maintenance_staff_for(*, car_id=None, branch_id=None):
    """Users who handle a new request for this car or branch."""
    if car_id:
        return list(_active_users_in(CENTRAL_NOTIFY_GROUPS))
    if not branch_id:
        return []
    users = []
    for user in _active_users_in(BRANCH_NOTIFY_GROUPS):
        names = {group.name for group in user.groups.all()}
        if names & LEGACY_MAINT_GROUPS:
            users.append(user)
            continue
        branch_ids = managed_branch_ids(user)
        if not branch_ids or branch_id in branch_ids:
            users.append(user)
    return users


def fleet_managers():
    return list(_active_users_in(FLEET_MANAGER_GROUPS))
