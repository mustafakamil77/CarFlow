"""Progressive Web App endpoints: manifest, service worker and offline page.

All three are public (see LoginRequiredMiddleware): browsers fetch them
before or without a session, and the offline page holds no data.
"""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.urls import reverse
from django.utils.translation import get_language, get_language_bidi
from django.utils.translation import gettext as _
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET

THEME_COLOR = "#0F1B2D"
BACKGROUND_COLOR = "#F3F5F8"


def _icons():
    return [
        {"src": static("pwa/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": static("pwa/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": static("pwa/icon-maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ]


@require_GET
@cache_control(max_age=3600)
def manifest(request):
    shortcut_icon = [{"src": static("pwa/icon-192.png"), "sizes": "192x192", "type": "image/png"}]
    data = {
        "id": "/",
        "name": _("CarFlow — Fleet Management"),
        "short_name": "CarFlow",
        "description": _("Manage vehicles, maintenance and requests."),
        "lang": get_language(),
        "dir": "rtl" if get_language_bidi() else "ltr",
        "start_url": "/?source=pwa",
        "scope": "/",
        "display": "standalone",
        "orientation": "any",
        "background_color": BACKGROUND_COLOR,
        "theme_color": THEME_COLOR,
        "icons": _icons(),
        "shortcuts": [
            {"name": _("Vehicles"), "url": reverse("fleet:car_list"), "icons": shortcut_icon},
            {"name": _("Maintenance requests"), "url": reverse("maintenance:request_list"), "icons": shortcut_icon},
        ],
    }
    return HttpResponse(
        json.dumps(data, ensure_ascii=False, indent=2),
        content_type="application/manifest+json; charset=utf-8",
    )


@lru_cache(maxsize=1)
def _cache_version():
    """Changes whenever the worker, the offline page, icons or translations
    change, so browsers install the new worker and drop old caches."""
    digest = hashlib.sha256()
    base = Path(settings.BASE_DIR)
    for rel in (
        "templates/pwa/sw.js",
        "templates/pwa/offline.html",
        "static/pwa/icon-192.png",
        "locale/ar/LC_MESSAGES/django.mo",
    ):
        path = base / rel
        if path.exists():
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


@require_GET
def service_worker(request):
    offline_url = reverse("pwa:offline")
    config = {
        "version": _cache_version(),
        "offlineUrl": offline_url,
        "staticUrl": settings.STATIC_URL,
        "precache": [offline_url, static("pwa/icon-192.png"), static("pwa/favicon-32.png")],
        "defaultIcon": static("pwa/icon-192.png"),
        "badgeIcon": static("pwa/favicon-32.png"),
        # Never cached: private files, admin, auth, language switch and the
        # public QR forms. Any path containing /api/ is skipped as well.
        "bypassPrefixes": [settings.MEDIA_URL, "/admin/", "/accounts/", "/i18n/", "/r/", "/b/"],
    }
    body = render_to_string("pwa/sw.js", {"config": json.dumps(config)})
    response = HttpResponse(body, content_type="application/javascript; charset=utf-8")
    # Browsers must always check for a new worker.
    response["Cache-Control"] = "no-cache"
    response["Service-Worker-Allowed"] = "/"
    return response


@require_GET
@cache_control(no_cache=True)
def offline(request):
    return render(request, "pwa/offline.html")
