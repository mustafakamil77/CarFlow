from django.conf import settings
from django.http import Http404
from django.views.static import serve


def _harden(response):
    # Uploaded files must never be sniffed as HTML/JS, cached by shared
    # proxies, or embedded by other sites.
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, max-age=3600"
    response["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
    return response


def serve_media_file(request, path):
    return _harden(serve(request, path, document_root=settings.MEDIA_ROOT))


def protected_media(request, path):
    """Serve MEDIA_ROOT files to logged-in users only.

    Anonymous requests never reach here (LoginRequiredMiddleware redirects
    them); the check is repeated so the view is safe on its own.
    """
    if not request.user.is_authenticated:
        raise Http404
    return serve_media_file(request, path)
