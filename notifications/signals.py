from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from maintenance.models import MaintenanceRequest
from pending_requests.models import PendingMaintenanceReport

from . import services


@receiver(pre_save, sender=MaintenanceRequest)
def remember_previous_status(sender, instance, raw=False, **kwargs):
    if raw or not instance.pk:
        instance._previous_status = None
        return
    instance._previous_status = (
        MaintenanceRequest.objects.filter(pk=instance.pk).values_list("status", flat=True).first()
    )


@receiver(post_save, sender=MaintenanceRequest)
def maintenance_request_saved(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    if created:
        # Requests created by approving a QR report start as approved/in
        # progress; the staff were already told about the report itself.
        if instance.status == "new":
            services.notify_new_maintenance_request(instance)
        return
    previous = getattr(instance, "_previous_status", None)
    if instance.status == "completed" and previous != "completed":
        services.notify_maintenance_completed(instance, by=getattr(instance, "_changed_by", None))


@receiver(post_save, sender=PendingMaintenanceReport)
def pending_maintenance_saved(sender, instance, created, raw=False, **kwargs):
    if not raw and created and instance.status == "pending":
        services.notify_new_pending_maintenance(instance)
