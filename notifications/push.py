"""Web Push delivery (runs in the django-q worker).

Needs VAPID keys in the environment (see .env.example). A subscription the
push service reports as gone (404/410) is deleted.
"""

import json
import logging

from django.conf import settings
from django.utils import timezone, translation

from .models import Notification, PushSubscription

logger = logging.getLogger(__name__)

GONE_STATUSES = {404, 410}
TTL_SECONDS = 24 * 60 * 60


def _payload(notification, language):
    with translation.override(language):
        return json.dumps(
            {
                "title": str(notification.title),
                "body": str(notification.body),
                "url": notification.url or "/",
                "tag": f"{notification.kind}-{notification.params.get('request_id') or notification.pk}",
                "lang": language,
                "dir": "rtl" if translation.get_language_bidi() else "ltr",
            },
            ensure_ascii=False,
        )


def send_to_subscription(subscription, payload):
    """Send one payload; returns True on success. Deletes dead endpoints."""
    from pywebpush import WebPushException, webpush

    try:
        webpush(
            subscription_info={
                "endpoint": subscription.endpoint,
                "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
            },
            data=payload,
            vapid_private_key=settings.WEBPUSH_VAPID_PRIVATE_KEY,
            vapid_claims={"sub": settings.WEBPUSH_VAPID_SUBJECT},
            ttl=TTL_SECONDS,
            timeout=10,
        )
    except WebPushException as exc:
        status = getattr(exc.response, "status_code", None)
        if status in GONE_STATUSES:
            subscription.delete()
        else:
            logger.warning("Web push failed for subscription %s: %s", subscription.pk, status or exc)
        return False
    PushSubscription.objects.filter(pk=subscription.pk).update(last_success_at=timezone.now())
    return True


def deliver(notification_ids):
    if not getattr(settings, "WEBPUSH_ENABLED", False):
        return 0
    sent = 0
    notifications = Notification.objects.filter(pk__in=notification_ids).select_related("recipient")
    for notification in notifications:
        for subscription in PushSubscription.objects.filter(user_id=notification.recipient_id):
            if send_to_subscription(subscription, _payload(notification, subscription.language)):
                sent += 1
    return sent
