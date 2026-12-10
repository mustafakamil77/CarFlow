from django.conf import settings

from .models import Notification

RECENT_COUNT = 6


def notifications(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    cache = {}

    # Callables: queried only by templates that show the bell, once each.
    def recent():
        if "recent" not in cache:
            cache["recent"] = list(Notification.objects.filter(recipient=user)[:RECENT_COUNT])
        return cache["recent"]

    def unread():
        if "unread" not in cache:
            cache["unread"] = Notification.objects.filter(recipient=user, read_at__isnull=True).count()
        return cache["unread"]

    return {
        "notifications_recent": recent,
        "notifications_unread": unread,
        "webpush_public_key": settings.WEBPUSH_VAPID_PUBLIC_KEY if settings.WEBPUSH_ENABLED else "",
    }
