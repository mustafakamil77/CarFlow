from django import forms
from django.utils.translation import gettext_lazy as _
from datetime import datetime
from django.forms import inlineformset_factory
from .models import Branch, BranchDocument, Car, CarImage, CarDocument, CarEvent, CarCost
from staff.models import Employee
try:
    from .models import CarCondition  # قد لا يكون موجوداً في المخطط الجديد
except Exception:
    CarCondition = None


class CarImageForm(forms.ModelForm):
    class Meta:
        model = CarImage
        fields = ["image", "position"]
        labels = {
            "image": _("Photo"),
            "position": _("Position"),
        }
        widgets = {
            "image": forms.ClearableFileInput(attrs={"class": "cf-file"}),
            "position": forms.RadioSelect(attrs={"class": "flex flex-wrap gap-3"}),
        }


if CarCondition:
    class CarConditionForm(forms.ModelForm):
        class Meta:
            model = CarCondition
            fields = ["odometer", "fuel_level", "health_score", "notes"]
            labels = {
                "odometer": _("Odometer"),
                "fuel_level": _("Fuel level (%)"),
                "health_score": _("Condition score"),
                "notes": _("Notes"),
            }
            widgets = {
                "recorded_at": forms.DateTimeInput(
                    attrs={"type": "datetime-local", "class": "cf-input"}
                ),
                "odometer": forms.NumberInput(attrs={"class": "cf-input", "min": "0", "step": "1"}),
                "fuel_level": forms.NumberInput(
                    attrs={"class": "cf-input", "min": "0", "max": "100", "step": "1"}
                ),
                "health_score": forms.NumberInput(
                    attrs={"class": "cf-input", "min": "0", "max": "100", "step": "1"}
                ),
                "notes": forms.Textarea(attrs={"class": "cf-input", "rows": 3}),
            }
else:
    # تعريف بديل لتجنّب فشل الاستيراد في العروض القديمة إن لم يعد نموذج CarCondition موجوداً
    class CarConditionForm(forms.Form):
        pass


class CarForm(forms.ModelForm):
    class Meta:
        model = Car
        fields = [
            "plate_number",
            "brand",
            "vehicle_type",
            "year",
            "vin",
            "status",
            "region",
            "department",
            "notes",
        ]
        labels = {
            "plate_number": _("Plate number"),
            "brand": _("Brand"),
            "vehicle_type": _("Vehicle type"),
            "year": _("Year"),
            "vin": _("VIN"),
            "status": _("Status"),
            "region": _("Region"),
            "department": _("Department"),
            "notes": _("Notes"),
        }
        widgets = {
            "plate_number": forms.TextInput(attrs={"class": "cf-input"}),
            "brand": forms.TextInput(attrs={"class": "cf-input"}),
            "vehicle_type": forms.Select(attrs={"class": "cf-input"}),
            "year": forms.NumberInput(attrs={"class": "cf-input"}),
            "vin": forms.TextInput(attrs={"class": "cf-input"}),
            "status": forms.Select(attrs={"class": "cf-input"}),
            "region": forms.Select(attrs={"class": "cf-input"}),
            "department": forms.Select(attrs={"class": "cf-input"}),
            "notes": forms.Textarea(attrs={"class": "cf-input", "rows": 3}),
        }

    def clean_year(self):
        year = self.cleaned_data.get("year")
        current_year = datetime.utcnow().year
        if year is None or year < 1980 or year > current_year + 1:
            raise forms.ValidationError(_("Enter a reasonable year."))
        return year

    # لا توجد إحداثيات أو حالة تفعيل في المخطط الجديد، إزالة التحقق القديم


class BranchForm(forms.ModelForm):
    class Meta:
        model = Branch
        fields = [
            "name",
            "legal_name",
            "address",
            "contact_phone",
            "contact_email",
            "manager",
            "region",
            "department",
            "start_date",
            "notes",
            "is_active",
            "qr_enabled",
        ]
        labels = {
            "name": _("Name"),
            "legal_name": _("Legal name"),
            "address": _("Address"),
            "contact_phone": _("Phone"),
            "contact_email": _("Email"),
            "manager": _("Manager"),
            "region": _("Region"),
            "department": _("Department"),
            "start_date": _("Opening date"),
            "notes": _("Notes"),
            "is_active": _("Active"),
            "qr_enabled": _("QR reports enabled"),
        }
        widgets = {
            "name": forms.TextInput(attrs={"class": "cf-input"}),
            "legal_name": forms.TextInput(attrs={"class": "cf-input"}),
            "address": forms.Textarea(attrs={"class": "cf-input", "rows": 3}),
            "contact_phone": forms.TextInput(attrs={"class": "cf-input"}),
            "contact_email": forms.EmailInput(attrs={"class": "cf-input"}),
            "manager": forms.Select(attrs={"class": "cf-input"}),
            "region": forms.Select(attrs={"class": "cf-input"}),
            "department": forms.Select(attrs={"class": "cf-input"}),
            "start_date": forms.DateInput(attrs={"type": "date", "class": "cf-input"}),
            "notes": forms.Textarea(attrs={"class": "cf-input", "rows": 3}),
            "is_active": forms.CheckboxInput(attrs={"class": "cf-check"}),
            "qr_enabled": forms.CheckboxInput(attrs={"class": "cf-check"}),
        }


# Inline formset to attach up to 5 optional images to a Car
CarImageFormSet = inlineformset_factory(
    parent_model=Car,
    model=CarImage,
    fields=["image", "position"],
    extra=5,
    max_num=5,
    can_delete=False,
    labels={"image": _("Photo"), "position": _("Position")},
    widgets={
        "image": forms.ClearableFileInput(attrs={"class": "cf-file"}),
        "position": forms.RadioSelect(attrs={"class": "flex flex-wrap gap-3"}),
    },
)


class CarDocumentForm(forms.ModelForm):
    class Meta:
        model = CarDocument
        fields = ["document_type", "number", "issue_date", "expiry_date", "image"]
        labels = {
            "document_type": _("Document type"),
            "number": _("Number"),
            "issue_date": _("Issue date"),
            "expiry_date": _("Expiry date"),
            "image": _("Scan or photo"),
        }
        widgets = {
            "document_type": forms.Select(attrs={"class": "cf-input"}),
            "number": forms.TextInput(attrs={"class": "cf-input"}),
            "issue_date": forms.DateInput(attrs={"type": "date", "class": "cf-input"}),
            "expiry_date": forms.DateInput(attrs={"type": "date", "class": "cf-input"}),
            "image": forms.ClearableFileInput(attrs={"class": "cf-file"}),
        }


class BranchDocumentForm(forms.ModelForm):
    class Meta:
        model = BranchDocument
        fields = ["document_type", "number", "issue_date", "expiry_date", "file"]
        labels = {
            "document_type": _("Document type"),
            "number": _("Number"),
            "issue_date": _("Issue date"),
            "expiry_date": _("Expiry date"),
            "file": _("File"),
        }
        widgets = {
            "document_type": forms.Select(attrs={"class": "cf-input"}),
            "number": forms.TextInput(attrs={"class": "cf-input"}),
            "issue_date": forms.DateInput(attrs={"type": "date", "class": "cf-input"}),
            "expiry_date": forms.DateInput(attrs={"type": "date", "class": "cf-input"}),
            "file": forms.ClearableFileInput(attrs={"class": "cf-file"}),
        }


class CarEventForm(forms.ModelForm):
    class Meta:
        model = CarEvent
        fields = ["event_type", "odometer", "notes"]
        labels = {
            "event_type": _("Event type"),
            "odometer": _("Odometer"),
            "notes": _("Notes"),
        }
        widgets = {
            "event_type": forms.Select(attrs={"class": "cf-input"}),
            "odometer": forms.NumberInput(attrs={"class": "cf-input", "min": "0", "step": "1"}),
            "notes": forms.Textarea(attrs={"class": "cf-input", "rows": 4}),
        }


class CarCostForm(forms.ModelForm):
    class Meta:
        model = CarCost
        fields = [
            "category",
            "amount",
            "cost_date",
            "description",
            "vendor",
            "invoice_number",
            "maintenance_request",
        ]
        labels = {
            "category": _("Category"),
            "amount": _("Amount"),
            "cost_date": _("Date"),
            "description": _("Description"),
            "vendor": _("Vendor"),
            "invoice_number": _("Invoice number"),
            "maintenance_request": _("Maintenance request"),
        }
        widgets = {
            "category": forms.Select(attrs={"class": "cf-input"}),
            "amount": forms.NumberInput(attrs={"class": "cf-input", "min": "0", "step": "0.01"}),
            "cost_date": forms.DateInput(attrs={"type": "date", "class": "cf-input"}),
            "description": forms.TextInput(attrs={"class": "cf-input"}),
            "vendor": forms.TextInput(attrs={"class": "cf-input"}),
            "invoice_number": forms.TextInput(attrs={"class": "cf-input"}),
            "maintenance_request": forms.Select(attrs={"class": "cf-input"}),
        }


class CarHandoverForm(forms.Form):
    driver = forms.ModelChoiceField(label=_("Driver"),
        queryset=Employee.objects.select_related("user").all(),
        widget=forms.Select(attrs={"class": "cf-input"}),
    )
    start_odometer = forms.IntegerField(label=_("Odometer at handover"), widget=forms.NumberInput(attrs={"class": "cf-input", "min": "0", "step": "1"}))
    notes = forms.CharField(label=_("Notes"), required=False, widget=forms.Textarea(attrs={"class": "cf-input", "rows": 4}))
    image_front = forms.ImageField(label=_("Front photo"),
        required=False,
        widget=forms.ClearableFileInput(
            attrs={
                "class": "cf-file",
                "accept": "image/jpeg,image/png",
            }
        ),
    )
    image_rear = forms.ImageField(label=_("Rear photo"),
        required=False,
        widget=forms.ClearableFileInput(
            attrs={
                "class": "cf-file",
                "accept": "image/jpeg,image/png",
            }
        ),
    )
    image_left = forms.ImageField(label=_("Left side photo"),
        required=False,
        widget=forms.ClearableFileInput(
            attrs={
                "class": "cf-file",
                "accept": "image/jpeg,image/png",
            }
        ),
    )
    image_right = forms.ImageField(label=_("Right side photo"),
        required=False,
        widget=forms.ClearableFileInput(
            attrs={
                "class": "cf-file",
                "accept": "image/jpeg,image/png",
            }
        ),
    )
    image_interior = forms.ImageField(label=_("Interior photo"),
        required=False,
        widget=forms.ClearableFileInput(
            attrs={
                "class": "cf-file",
                "accept": "image/jpeg,image/png",
            }
        ),
    )

    def clean(self):
        cleaned_data = super().clean()
        max_bytes = 150 * 1024
        allowed_types = {"image/jpeg", "image/png"}
        for field_name in ("image_front", "image_rear", "image_left", "image_right", "image_interior"):
            f = cleaned_data.get(field_name)
            if not f:
                continue
            content_type = getattr(f, "content_type", None)
            if content_type and content_type not in allowed_types:
                self.add_error(field_name, _("Only JPEG and PNG images are allowed."))
                continue
            if getattr(f, "size", 0) > max_bytes:
                self.add_error(field_name, _("Image size must be 150KB or less."))
        return cleaned_data


class CarHandoverEventEditForm(forms.ModelForm):
    driver = forms.ModelChoiceField(label=_("Driver"),
        queryset=Employee.objects.select_related("user").all(),
        widget=forms.Select(attrs={"class": "cf-input"}),
    )

    class Meta:
        model = CarEvent
        fields = ["odometer", "notes"]
        labels = {
            "odometer": _("Odometer"),
            "notes": _("Notes"),
        }
        widgets = {
            "odometer": forms.NumberInput(attrs={"class": "cf-input", "min": "0", "step": "1"}),
            "notes": forms.Textarea(attrs={"class": "cf-input", "rows": 4}),
        }

    def __init__(self, *args, assignment=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.assignment = assignment
        if assignment is not None:
            self.fields["driver"].initial = assignment.driver_id
        self.fields["odometer"].required = False

    def clean_odometer(self):
        odometer = self.cleaned_data.get("odometer")
        if odometer is None:
            return odometer
        if odometer < 0:
            raise forms.ValidationError(_("Odometer must be 0 or greater."))
        return odometer


class CarReturnForm(forms.Form):
    end_odometer = forms.IntegerField(label=_("Odometer at return"), widget=forms.NumberInput(attrs={"class": "cf-input", "min": "0", "step": "1"}))
    notes = forms.CharField(label=_("Notes"), required=False, widget=forms.Textarea(attrs={"class": "cf-input", "rows": 4}))
    scratches_notes = forms.CharField(label=_("Scratches and damage"), required=False, widget=forms.Textarea(attrs={"class": "cf-input", "rows": 3}))
    cleanliness_notes = forms.CharField(label=_("Cleanliness"), required=False, widget=forms.Textarea(attrs={"class": "cf-input", "rows": 3}))
    fuel_level = forms.IntegerField(label=_("Fuel level (%)"), required=False, widget=forms.NumberInput(attrs={"class": "cf-input", "min": "0", "max": "100", "step": "1"}))
    image_front = forms.ImageField(label=_("Front photo"), required=False, widget=forms.ClearableFileInput(attrs={"class": "cf-file"}))
    image_rear = forms.ImageField(label=_("Rear photo"), required=False, widget=forms.ClearableFileInput(attrs={"class": "cf-file"}))
    image_interior = forms.ImageField(label=_("Interior photo"), required=False, widget=forms.ClearableFileInput(attrs={"class": "cf-file"}))


class MultiFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    def clean(self, data, initial=None):
        if not data:
            return []
        if not isinstance(data, (list, tuple)):
            data = [data]
        cleaned_files = []
        for item in data:
            cleaned_files.append(forms.ImageField.clean(self, item, initial))
        return cleaned_files


class MultipleUploadField(forms.FileField):
    def clean(self, data, initial=None):
        if not data:
            return []
        if not isinstance(data, (list, tuple)):
            data = [data]

        cleaned_files = []
        image_cleaner = forms.ImageField()
        for item in data:
            if not item:
                continue
            filename = (getattr(item, "name", "") or "").lower()
            content_type = (getattr(item, "content_type", "") or "").lower()

            is_pdf = filename.endswith(".pdf") or content_type == "application/pdf"
            is_image = content_type.startswith("image/") or any(
                filename.endswith(ext) for ext in [".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"]
            )

            if is_pdf:
                cleaned_files.append(super().clean(item, initial))
                continue

            if is_image:
                cleaned_files.append(image_cleaner.clean(item, initial))
                continue

            raise forms.ValidationError(_("Only images and PDF files are allowed."))

        return cleaned_files


class CarAccidentForm(forms.Form):
    liability_percent = forms.IntegerField(label=_("Liability (%)"),
        required=False,
        widget=forms.NumberInput(attrs={"class": "cf-input", "min": "0", "max": "100", "step": "1"}),
    )
    notes = forms.CharField(label=_("Notes"),
        required=False,
        widget=forms.Textarea(attrs={"class": "cf-input", "rows": 4}),
    )
    attachments = MultipleUploadField(label=_("Attachments"),
        required=False,
        widget=MultiFileInput(attrs={"class": "cf-file", "multiple": True, "accept": "image/*,application/pdf"}),
    )
