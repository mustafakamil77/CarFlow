from django import forms
from django.utils.translation import gettext_lazy as _

from .models import MaintenanceImage, MaintenanceRequest

DATETIME_FORMATS = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"]


class MultiFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    def clean(self, data, initial=None):
        if not data:
            return []
        if not isinstance(data, (list, tuple)):
            data = [data]
        return [forms.ImageField.clean(self, item, initial) for item in data]


def _photos_field():
    return MultipleImageField(
        label=_("Photos"),
        required=False,
        widget=MultiFileInput(attrs={"class": "cf-file", "multiple": True, "accept": "image/*"}),
    )


def _datetime_field(label):
    """Shown and read in local time."""
    return forms.DateTimeField(
        label=label,
        required=False,
        input_formats=DATETIME_FORMATS,
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local", "class": "cf-input"}, format="%Y-%m-%dT%H:%M"
        ),
    )


LABELS = {
    "car": _("Vehicle"),
    "title": _("Title"),
    "description": _("Description"),
    "status": _("Status"),
}
WIDGETS = {
    "car": forms.Select(attrs={"class": "cf-input"}),
    "title": forms.TextInput(attrs={"class": "cf-input"}),
    "description": forms.Textarea(attrs={"class": "cf-input", "rows": 4}),
    "status": forms.Select(attrs={"class": "cf-input"}),
}


class MaintenanceRequestForm(forms.ModelForm):
    images = _photos_field()

    class Meta:
        model = MaintenanceRequest
        fields = ["car", "title", "description"]
        labels = LABELS
        widgets = WIDGETS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # This form only creates vehicle requests; without a vehicle the
        # database refuses the row.
        self.fields["car"].required = True


class MaintenanceImageForm(forms.ModelForm):
    class Meta:
        model = MaintenanceImage
        fields = ["image", "caption"]
        labels = {"image": _("Photo"), "caption": _("Caption")}
        widgets = {
            "image": forms.ClearableFileInput(attrs={"class": "cf-file", "accept": "image/*"}),
            "caption": forms.TextInput(attrs={"class": "cf-input"}),
        }


class MaintenanceRequestEditForm(forms.ModelForm):
    created_at = _datetime_field(_("Created"))

    class Meta:
        model = MaintenanceRequest
        fields = ["title", "description", "status"]
        labels = LABELS
        widgets = WIDGETS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial.setdefault("created_at", self.instance.created_at)


class MaintenanceCompleteForm(forms.Form):
    completion_comment = forms.CharField(
        label=_("What was done"),
        required=False,
        widget=forms.Textarea(attrs={"class": "cf-input", "rows": 4}),
    )
    completed_at = _datetime_field(_("Completed on"))
    images = _photos_field()


class MaintenanceRejectForm(forms.Form):
    reason = forms.CharField(
        label=_("Reason for rejection"),
        widget=forms.Textarea(attrs={"class": "cf-input", "rows": 3}),
    )
