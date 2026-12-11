from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Notification(models.Model):
    """One in-app notification for one user. The text is built from
    ``kind`` and ``params`` when shown, so it follows the reader's language."""

    class Kind(models.TextChoices):
        MAINTENANCE_NEW = "maintenance_new", _("New maintenance request")
        MAINTENANCE_COMPLETED = "maintenance_completed", _("Maintenance completed")
        PENDING_MAINTENANCE_NEW = "pending_maintenance_new", _("New maintenance report")

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    kind = models.CharField(max_length=40, choices=Kind.choices)
    params = models.JSONField(default=dict, blank=True)
    url = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["recipient", "read_at"])]

    def __str__(self):
        return f"{self.get_kind_display()} → {self.recipient}"

    @property
    def is_read(self):
        return self.read_at is not None

    @property
    def title(self):
        from .messages import render_title

        return render_title(self)

    @property
    def body(self):
        from .messages import render_body

        return render_body(self)


class PushSubscription(models.Model):
    """A browser's Web Push endpoint for a user (one per device/browser)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions"
    )
    endpoint = models.URLField(max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    language = models.CharField(max_length=10, default=settings.LANGUAGE_CODE)
    user_agent = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_success_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user} ({self.user_agent[:40]})"
