from django.views.generic import TemplateView, View
from ..models import Car, CarEvent, CarEventImage
from django.views.generic.edit import FormView
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.contrib.auth.mixins import LoginRequiredMixin
from accounts.permissions import FleetManagerRequiredMixin as ManagerRequiredMixin, visible_cars
from ..forms import (
    CarAccidentForm,
)
from ..services import record_accident
from django.utils.translation import gettext_lazy as _


class CarAccidentCreateView(ManagerRequiredMixin, FormView):
    form_class = CarAccidentForm
    template_name = "fleet/car_accident_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.car = get_object_or_404(Car, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["car"] = self.car
        ctx["current_assignment"] = (
            self.car.assignments.select_related("driver__user").filter(end_date__isnull=True).order_by("-start_date").first()
        )
        ctx["accident_event"] = None
        ctx["accident_images"] = []
        return ctx

    def get_initial(self):
        return super().get_initial()

    def form_valid(self, form):
        try:
            record_accident(
                car=self.car,
                notes=form.cleaned_data.get("notes", ""),
                liability_percent=form.cleaned_data.get("liability_percent"),
                images=form.cleaned_data.get("attachments") or [],
                created_by=self.request.user if self.request.user.is_authenticated else None,
            )
        except Exception as e:
            form.add_error(None, str(e))
            return self.form_invalid(form)
        messages.success(self.request, _("Accident added successfully."))
        return redirect("fleet:car_detail", pk=self.car.pk)


class CarAccidentDetailView(LoginRequiredMixin, TemplateView):
    template_name = "fleet/accident_detail.html"

    def dispatch(self, request, *args, **kwargs):
        self.car = get_object_or_404(visible_cars(request.user), pk=kwargs["car_pk"])
        self.event = get_object_or_404(CarEvent, pk=kwargs["event_pk"], car=self.car, event_type="accident")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        try:
            condition = self.event.condition
        except Exception:
            from ..models import CarEventCondition
            condition = CarEventCondition.objects.create(event=self.event)
        ctx["car"] = self.car
        ctx["accident_event"] = self.event
        ctx["condition"] = condition
        ctx["images"] = list(self.event.images.all().order_by("created_at"))
        ctx["attachments"] = list(self.event.attachments.all().order_by("created_at"))
        return ctx


class CarAccidentUpdateView(ManagerRequiredMixin, FormView):
    form_class = CarAccidentForm
    template_name = "fleet/car_accident_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.car = get_object_or_404(Car, pk=kwargs["car_pk"])
        self.event = get_object_or_404(CarEvent, pk=kwargs["event_pk"], car=self.car, event_type="accident")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["car"] = self.car
        ctx["current_assignment"] = (
            self.car.assignments.select_related("driver__user").filter(end_date__isnull=True).order_by("-start_date").first()
        )
        ctx["accident_event"] = self.event
        ctx["accident_images"] = list(self.event.images.all().order_by("created_at"))
        ctx["accident_attachments"] = list(self.event.attachments.all().order_by("created_at"))
        return ctx

    def get_initial(self):
        initial = super().get_initial()
        try:
            condition = self.event.condition
        except Exception:
            condition = None
        initial["notes"] = self.event.notes
        initial["liability_percent"] = getattr(condition, "liability_percent", None)
        return initial

    def form_valid(self, form):
        try:
            condition = self.event.condition
        except Exception:
            from ..models import CarEventCondition
            condition = CarEventCondition.objects.create(event=self.event)

        self.event.notes = form.cleaned_data.get("notes", "")
        self.event.save(update_fields=["notes"])

        condition.liability_percent = form.cleaned_data.get("liability_percent")
        condition.save(update_fields=["liability_percent"])

        uploads = form.cleaned_data.get("attachments") or []
        for uploaded in uploads:
            if not uploaded:
                continue
            name = (getattr(uploaded, "name", "") or "").lower()
            content_type = (getattr(uploaded, "content_type", "") or "").lower()
            if name.endswith(".pdf") or content_type == "application/pdf":
                from ..models import CarEventAttachment
                CarEventAttachment.objects.create(event=self.event, file=uploaded)
                continue
            CarEventImage.objects.create(event=self.event, image=uploaded, caption="")

        messages.success(self.request, _("Accident updated successfully."))
        return redirect("fleet:car_detail", pk=self.car.pk)


class CarAccidentDeleteView(ManagerRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        car = get_object_or_404(Car, pk=kwargs["car_pk"])
        event = get_object_or_404(CarEvent, pk=kwargs["event_pk"], car=car, event_type="accident")
        event.delete()
        messages.success(request, _("Accident deleted successfully."))
        return redirect("fleet:car_detail", pk=car.pk)
