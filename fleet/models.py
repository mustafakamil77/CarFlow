from django.db import models
from django.utils.translation import gettext_lazy as _, pgettext_lazy
from django.conf import settings

import secrets
from io import BytesIO

from django.core.files.base import ContentFile
from django.utils.text import slugify


class Car(models.Model):

    STATUS_CHOICES = [
        ("available", pgettext_lazy("car status", "Available")),
        ("assigned", pgettext_lazy("car status", "Assigned")),
        ("maintenance", pgettext_lazy("car status", "Maintenance")),
        ("inactive", pgettext_lazy("car status", "Inactive")),
    ]

    VEHICLE_TYPE_CHOICES = [
        ("Sedan", _("Sedan")),
        ("Reefer Van", _("Chiller Van")),
        ("Reefer Truck", _("Reefer Truck")),
        ("Reefer Pickup", _("Reefer Pickup")),
    ]

    plate_number = models.CharField(max_length=20, unique=True, db_index=True)
    brand = models.CharField(max_length=100, default='Unknown')
    vehicle_type = models.CharField(max_length=100, choices=VEHICLE_TYPE_CHOICES, verbose_name="Vehicle Type", default="Sedan")
    year = models.PositiveIntegerField()
    vin = models.CharField(max_length=64, blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="available",
        db_index=True,
    )

    region = models.ForeignKey(
        "accounts.Region",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cars",
    )

    department = models.ForeignKey(
        "accounts.Department",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cars",
        db_index=True,
    )

    notes = models.TextField(blank=True)

    current_mileage = models.PositiveIntegerField(default=0, db_index=True)

    qr_token = models.CharField(max_length=128, unique=True, null=True, blank=True, db_index=True)
    qr_enabled = models.BooleanField(default=True, db_index=True)
    qr_code_image = models.ImageField(upload_to="qr_codes/", null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["plate_number"]

    def get_qr_url(self):
        base = getattr(settings, "QR_PUBLIC_BASE_URL", "").rstrip("/")
        if not base or not self.qr_token:
            return ""
        return f"{base}/r/{self.qr_token}/"

    @staticmethod
    def _generate_qr_token():
        return secrets.token_urlsafe(32)

    def ensure_qr_token(self):
        if self.qr_token:
            return
        while True:
            token = self._generate_qr_token()
            if len(token) < 32:
                continue
            if not Car.objects.filter(qr_token=token).exists():
                self.qr_token = token
                return

    def generate_qr_code_image(self, *, force=False):
        if not self.qr_enabled:
            return
        self.ensure_qr_token()
        url = self.get_qr_url()
        if not url:
            return
        if self.qr_code_image and not force:
            return

        import qrcode

        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=10,
            border=4,
        )
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")

        buffer = BytesIO()
        img.save(buffer, format="PNG")
        buffer.seek(0)

        plate = slugify(self.plate_number or "vehicle") or "vehicle"
        token_prefix = (self.qr_token or "")[:8]
        name = f"qr_{plate}_{self.pk or 'new'}_{token_prefix}.png"
        self.qr_code_image.save(name, ContentFile(buffer.getvalue()), save=False)

    def save(self, *args, **kwargs):
        self.ensure_qr_token()
        super().save(*args, **kwargs)
        if self.qr_enabled and not self.qr_code_image:
            self.generate_qr_code_image(force=True)
            if self.qr_code_image:
                super().save(update_fields=["qr_code_image"])

    def __str__(self):
        return self.plate_number


class Branch(models.Model):
    name = models.CharField(max_length=150, db_index=True)
    legal_name = models.CharField(max_length=200, blank=True)
    address = models.TextField(blank=True)

    contact_phone = models.CharField(max_length=50, blank=True)
    contact_email = models.EmailField(blank=True)

    manager = models.ForeignKey(
        "staff.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="managed_branches",
    )

    region = models.ForeignKey(
        "accounts.Region",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="branches",
    )

    department = models.ForeignKey(
        "accounts.Department",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="branches",
        db_index=True,
    )

    start_date = models.DateField(null=True, blank=True, db_index=True)

    notes = models.TextField(blank=True)

    is_active = models.BooleanField(default=True, db_index=True)

    qr_token = models.CharField(max_length=128, unique=True, null=True, blank=True, db_index=True)
    qr_enabled = models.BooleanField(default=True, db_index=True)
    qr_code_image = models.ImageField(upload_to="qr_codes/", null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def get_qr_url(self):
        base = getattr(settings, "QR_PUBLIC_BASE_URL", "").rstrip("/")
        if not base or not self.qr_token:
            return ""
        return f"{base}/b/{self.qr_token}/"

    @staticmethod
    def _generate_qr_token():
        return secrets.token_urlsafe(32)

    def ensure_qr_token(self):
        if self.qr_token:
            return
        while True:
            token = self._generate_qr_token()
            if len(token) < 32:
                continue
            if not Branch.objects.filter(qr_token=token).exists():
                self.qr_token = token
                return

    def generate_qr_code_image(self, *, force=False):
        if not self.qr_enabled:
            return
        self.ensure_qr_token()
        url = self.get_qr_url()
        if not url:
            return
        if self.qr_code_image and not force:
            return

        import qrcode

        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=10,
            border=4,
        )
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")

        buffer = BytesIO()
        img.save(buffer, format="PNG")
        buffer.seek(0)

        label = slugify(self.legal_name or self.name or "branch") or "branch"
        token_prefix = (self.qr_token or "")[:8]
        name = f"qr_branch_{label}_{self.pk or 'new'}_{token_prefix}.png"
        self.qr_code_image.save(name, ContentFile(buffer.getvalue()), save=False)

    def save(self, *args, **kwargs):
        self.ensure_qr_token()
        super().save(*args, **kwargs)
        if self.qr_enabled and not self.qr_code_image:
            self.generate_qr_code_image(force=True)
            if self.qr_code_image:
                super().save(update_fields=["qr_code_image"])

    def __str__(self):
        return self.legal_name or self.name


class CarDocument(models.Model):

    DOCUMENT_TYPES = [
        ("license", _("License")),
        ("transport_license", _("Transport License")),
        ("insurance", _("Insurance")),
        ("inspection", _("Inspection")),
    ]

    car = models.ForeignKey(
        Car,
        on_delete=models.CASCADE,
        related_name="documents"
    )

    document_type = models.CharField(max_length=32, choices=DOCUMENT_TYPES)

    number = models.CharField(max_length=100)

    issue_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)

    image = models.ImageField(
        upload_to="car_documents/",
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["car", "document_type"])
        ]


class BranchDocument(models.Model):
    DOCUMENT_TYPES = [
        ("operating_license", _("Operating License")),
        ("lease_contract", _("Lease Contract")),
        ("safety_certificate", _("Safety Certificate")),
        ("other", _("Other")),
    ]

    branch = models.ForeignKey(
        Branch,
        on_delete=models.CASCADE,
        related_name="documents",
    )

    document_type = models.CharField(max_length=32, choices=DOCUMENT_TYPES)

    number = models.CharField(max_length=100, blank=True)

    issue_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)

    file = models.FileField(upload_to="branch_documents/", null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["branch", "document_type"]),
        ]

class CarAssignment(models.Model):

    car = models.ForeignKey(
        Car,
        on_delete=models.CASCADE,
        related_name="assignments"
    )

    driver = models.ForeignKey(
        "staff.Employee",
        on_delete=models.CASCADE,
        related_name="car_assignments"
    )

    start_date = models.DateTimeField()
    end_date = models.DateTimeField(null=True, blank=True)

    start_odometer = models.PositiveIntegerField()
    end_odometer = models.PositiveIntegerField(null=True, blank=True)

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date"]

    @property
    def active(self):
        return self.end_date is None

    @property
    def region(self):
        return self.car.region


class CarEvent(models.Model):

    EVENT_TYPES = [
        ("inspection", _("Inspection")),
        ("handover", _("Handover")),
        ("return", _("Return")),
        ("maintenance", _("Maintenance")),
        ("accident", _("Accident")),
        ("status_change", _("Status Change")),
    ]

    car = models.ForeignKey(
        Car,
        on_delete=models.CASCADE,
        related_name="events"
    )

    event_type = models.CharField(max_length=32, choices=EVENT_TYPES)

    odometer = models.PositiveIntegerField(null=True, blank=True)

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["car", "-created_at"])
     
        ]
    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)

        if self.odometer:
            # لا تنزل العداد (حماية من الأخطاء)
            if self.car.current_mileage < self.odometer:
                self.car.current_mileage = self.odometer
                self.car.save(update_fields=["current_mileage"])
class CarEventCondition(models.Model):
    event = models.OneToOneField(
        CarEvent,
        on_delete=models.CASCADE,
        related_name="condition"
    )
    scratches_notes = models.TextField(blank=True)
    cleanliness_notes = models.TextField(blank=True)
    fuel_level = models.PositiveSmallIntegerField(null=True, blank=True)
    liability_percent = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
class CarEventImage(models.Model):

    event = models.ForeignKey(
        CarEvent,
        on_delete=models.CASCADE,
        related_name="images"
    )

    image = models.ImageField(upload_to="car_events/")

    caption = models.CharField(max_length=200, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def caption_label(self):
        """Photo positions are stored as keys ("front"); show them translated."""
        return dict(CarImage.POSITION_CHOICES).get(self.caption, self.caption)


class CarEventAttachment(models.Model):
    event = models.ForeignKey(
        CarEvent,
        on_delete=models.CASCADE,
        related_name="attachments"
    )
    file = models.FileField(upload_to="car_event_attachments/")
    created_at = models.DateTimeField(auto_now_add=True)
class CarImage(models.Model):

    POSITION_CHOICES = [
        ("front", _("Front")),
        ("rear", _("Rear")),
        ("left", _("Left")),
        ("right", _("Right")),
        ("interior", _("Interior")),
    ]

    car = models.ForeignKey(
        Car,
        on_delete=models.CASCADE,
        related_name="images"
    )

    image = models.ImageField(upload_to="car_images/")

    position = models.CharField(
        max_length=20,
        choices=POSITION_CHOICES,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)


class CarCost(models.Model):
    CATEGORY_CHOICES = [
        ("maintenance", _("Maintenance")),
        ("fuel", _("Fuel")),
        ("wash", _("Wash")),
        ("insurance", _("Insurance")),
        ("registration", _("Registration")),
        ("other", _("Other")),
    ]

    car = models.ForeignKey(
        Car,
        on_delete=models.CASCADE,
        related_name="costs"
    )

    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, db_index=True)

    amount = models.DecimalField(max_digits=12, decimal_places=2)

    cost_date = models.DateField(db_index=True)

    description = models.CharField(max_length=255, blank=True)

    vendor = models.CharField(max_length=200, blank=True)

    invoice_number = models.CharField(max_length=100, blank=True)

    maintenance_request = models.ForeignKey(
        "maintenance.MaintenanceRequest",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="costs"
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-cost_date", "-created_at"]
        indexes = [
            models.Index(fields=["car", "category", "cost_date"]),
        ]
