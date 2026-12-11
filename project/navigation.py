"""Main navigation: which menu items a user sees and which one is active.

The sidebar, the phone bottom bar and the page heading all read from here, so a
new page only needs the right URL namespace to light up the right item.
"""

from dataclasses import dataclass, field

from django.urls import reverse
from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class NavItem:
    key: str
    label: str
    url_name: str
    icon: str
    namespace: str = ""
    # url_name prefixes inside the namespace that belong to this item; empty = all.
    include: tuple = ()
    # url_name prefixes inside the namespace that belong to another item.
    exclude: tuple = ()
    perm: str = ""
    new_tab: bool = False
    short_label: str = field(default="")

    def matches(self, namespace, url_name):
        if namespace != self.namespace:
            return False
        if not self.namespace:
            return url_name == self.url_name
        if self.include and not url_name.startswith(self.include):
            return False
        return not (self.exclude and url_name.startswith(self.exclude))


SIDEBAR = (
    NavItem("home", _("Dashboard"), "home", "dashboard", short_label=_("Home")),
    NavItem("fleet", _("Fleet"), "fleet:car_list", "car", "fleet", exclude=("branch",)),
    NavItem("branches", _("Branches"), "fleet:branch_list", "building", "fleet", include=("branch",)),
    NavItem("fuel", _("Fuel"), "fuel:dashboard", "fuel", "fuel"),
    NavItem(
        "maintenance", _("Maintenance"), "maintenance:request_list", "wrench", "maintenance",
        exclude=("branch_", "mobile_"),
    ),
    NavItem(
        "branch_maintenance", _("Branch maintenance"), "maintenance:branch_request_list", "sitemap",
        "maintenance", include=("branch_",),
    ),
    NavItem(
        "pending", _("Pending requests"), "pending_requests:request_list", "clock", "pending_requests",
        perm="can_access_pending_requests", short_label=_("Requests"),
    ),
    NavItem("reports", _("Reports"), "reports:dashboard", "chart", "reports", exclude=("car_maintenance_report",)),
    NavItem(
        "car_maintenance_report", _("Car maintenance report"), "reports:car_maintenance_report", "file",
        "reports", include=("car_maintenance_report",), perm="can_view_car_maintenance_reports",
    ),
    NavItem("staff", _("Staff"), "staff:list", "users", "staff", perm="is_hr_admin"),
    NavItem("settings", _("Settings"), "accounts:settings", "settings", "accounts"),
)

# Field apps for maintenance staff; they open in their own full-screen layout.
FIELD_APPS = (
    NavItem("mobile_central", _("Central maintenance app"), "maintenance:mobile_central", "phone", new_tab=True),
    NavItem("mobile_branch", _("Branch maintenance app"), "maintenance:mobile_branch", "phone", new_tab=True),
)

NOTIFICATIONS = NavItem("notifications", _("Notifications"), "notifications:list", "bell", "notifications")

BOTTOM_KEYS = ("home", "fleet", "maintenance", "pending")


def _entry(item, active_key):
    return {
        "key": item.key,
        "label": item.label,
        "short_label": item.short_label or item.label,
        "url": reverse(item.url_name),
        "icon": item.icon,
        "new_tab": item.new_tab,
        "active": item.key == active_key,
    }


def navigation(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}

    from project.context_processors import permission_flags

    flags = permission_flags(user)
    visible = [item for item in SIDEBAR if not item.perm or flags.get(item.perm)]

    match = getattr(request, "resolver_match", None)
    namespace = match.namespace if match else ""
    url_name = (match.url_name or "") if match else ""
    current = next(
        (item for item in (*visible, NOTIFICATIONS) if item.matches(namespace, url_name)),
        None,
    )
    active_key = current.key if current else None

    by_key = {item.key: item for item in visible}
    bottom = [by_key[key] for key in BOTTOM_KEYS if key in by_key]
    if len(bottom) < len(BOTTOM_KEYS):
        bottom.append(NOTIFICATIONS)

    return {
        "nav_sidebar": [_entry(item, active_key) for item in visible],
        "nav_field_apps": [_entry(item, active_key) for item in FIELD_APPS],
        "nav_bottom": [_entry(item, active_key) for item in bottom],
        "nav_current": _entry(current, active_key) if current else None,
    }
