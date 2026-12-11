import json

from django.conf import settings
from django.core.paginator import Paginator
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import get_language
from django.views.decorators.http import require_GET, require_POST

from .models import Notification, PushSubscription

PAGE_SIZE = 20


@require_GET
def notification_list(request):
    qs = Notification.objects.filter(recipient=request.user)
    page = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "notifications/list.html", {"page_obj": page, "notifications": page.object_list})


@require_GET
def notification_open(request, pk):
    """Mark one notification read and go to what it is about."""
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=["read_at"])
    target = notification.url
    if not target or not url_has_allowed_host_and_scheme(target, allowed_hosts=None):
        return redirect("notifications:list")
    return redirect(target)


@require_POST
def mark_all_read(request):
    Notification.objects.filter(recipient=request.user, read_at__isnull=True).update(read_at=timezone.now())
    next_url = request.POST.get("next") or ""
    if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(next_url)
    return redirect("notifications:list")


@require_GET
def unread_count(request):
    count = Notification.objects.filter(recipient=request.user, read_at__isnull=True).count()
    return JsonResponse({"count": count})


def _json_body(request):
    try:
        return json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return None


@require_POST
def push_subscribe(request):
    if not settings.WEBPUSH_ENABLED:
        return JsonResponse({"ok": False, "message": "Push is not configured."}, status=503)
    data = _json_body(request)
    if not isinstance(data, dict):
        return HttpResponseBadRequest("Invalid JSON")
    endpoint = str(data.get("endpoint") or "")
    keys = data.get("keys") if isinstance(data.get("keys"), dict) else {}
    p256dh, auth = str(keys.get("p256dh") or ""), str(keys.get("auth") or "")
    if not endpoint.startswith("https://") or len(endpoint) > 1000 or not p256dh or not auth:
        return HttpResponseBadRequest("Invalid subscription")
    if len(p256dh) > 200 or len(auth) > 100:
        return HttpResponseBadRequest("Invalid subscription")
    language = get_language() or settings.LANGUAGE_CODE
    PushSubscription.objects.update_or_create(
        endpoint=endpoint,
        defaults={
            "user": request.user,
            "p256dh": p256dh,
            "auth": auth,
            "language": language,
            "user_agent": request.META.get("HTTP_USER_AGENT", "")[:300],
        },
    )
    return JsonResponse({"ok": True})


@require_POST
def push_unsubscribe(request):
    data = _json_body(request)
    if not isinstance(data, dict):
        return HttpResponseBadRequest("Invalid JSON")
    PushSubscription.objects.filter(user=request.user, endpoint=str(data.get("endpoint") or "")).delete()
    return JsonResponse({"ok": True})
