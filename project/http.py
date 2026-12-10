from django.conf import settings


def get_client_ip(request):
    """Best-effort real client IP.

    Behind Cloudflare Tunnel + Docker, REMOTE_ADDR is the Docker gateway.
    Proxy headers are only trusted when TRUST_PROXY_IP_HEADERS is enabled,
    because anyone reaching the app directly (e.g. an exposed port) can
    forge them.
    """
    meta = request.META
    if getattr(settings, "TRUST_PROXY_IP_HEADERS", False):
        cf_ip = (meta.get("HTTP_CF_CONNECTING_IP") or "").strip()
        if cf_ip:
            return cf_ip
        forwarded = (meta.get("HTTP_X_FORWARDED_FOR") or "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return meta.get("REMOTE_ADDR", "")
