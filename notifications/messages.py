"""Notification text, rendered in the active language when displayed."""

from django.utils.translation import gettext as _

from .models import Notification

TITLES = {
    Notification.Kind.MAINTENANCE_NEW: lambda p: _("New maintenance request"),
    Notification.Kind.MAINTENANCE_COMPLETED: lambda p: _("Maintenance completed"),
    Notification.Kind.PENDING_MAINTENANCE_NEW: lambda p: _("New maintenance report"),
}

BODIES = {
    Notification.Kind.MAINTENANCE_NEW: lambda p: _("%(target)s: %(title)s") % p,
    Notification.Kind.MAINTENANCE_COMPLETED: lambda p: _("%(target)s: %(title)s") % p,
    Notification.Kind.PENDING_MAINTENANCE_NEW: lambda p: _("Reported by QR for %(target)s") % p,
}


def _params(notification):
    params = {"target": "-", "title": ""}
    params.update(notification.params or {})
    return params


def render_title(notification):
    render = TITLES.get(notification.kind)
    return render(_params(notification)) if render else ""


def render_body(notification):
    render = BODIES.get(notification.kind)
    try:
        return render(_params(notification)) if render else ""
    except (KeyError, TypeError, ValueError):
        return ""
