from django.views.generic import TemplateView, View
from ..models import Car, CarDocument
from django.views.generic.edit import FormView
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.contrib.auth.mixins import LoginRequiredMixin
from accounts.permissions import FleetManagerRequiredMixin as ManagerRequiredMixin, visible_cars
from django.utils.translation import gettext_lazy as _
from ..forms import (
    CarDocumentForm,
)


class CarDocumentCreateView(ManagerRequiredMixin, FormView):
    form_class = CarDocumentForm
    template_name = "fleet/car_document_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.car = get_object_or_404(Car, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["car"] = self.car
        ctx["document"] = None
        return ctx

    def form_valid(self, form):
        instance = form.save(commit=False)
        instance.car = self.car
        instance.save()
        messages.success(self.request, _("Car document added successfully."))
        return redirect("fleet:car_detail", pk=self.car.pk)


class CarDocumentDetailView(LoginRequiredMixin, TemplateView):
    template_name = "fleet/car_document_detail.html"

    def dispatch(self, request, *args, **kwargs):
        self.car = get_object_or_404(visible_cars(request.user), pk=kwargs["car_pk"])
        self.document = get_object_or_404(CarDocument, pk=kwargs["doc_pk"], car=self.car)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["car"] = self.car
        ctx["document"] = self.document
        return ctx


class CarDocumentUpdateView(ManagerRequiredMixin, FormView):
    form_class = CarDocumentForm
    template_name = "fleet/car_document_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.car = get_object_or_404(Car, pk=kwargs["car_pk"])
        self.document = get_object_or_404(CarDocument, pk=kwargs["doc_pk"], car=self.car)
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.document
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["car"] = self.car
        ctx["document"] = self.document
        return ctx

    def form_valid(self, form):
        form.save()
        messages.success(self.request, _("Car document updated successfully."))
        return redirect("fleet:car_detail", pk=self.car.pk)


class CarDocumentDeleteView(ManagerRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        car = get_object_or_404(Car, pk=kwargs["car_pk"])
        document = get_object_or_404(CarDocument, pk=kwargs["doc_pk"], car=car)
        document.delete()
        messages.success(request, _("Car document deleted successfully."))
        return redirect("fleet:car_detail", pk=car.pk)
