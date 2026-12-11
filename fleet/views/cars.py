from django.views.generic import ListView, DetailView, TemplateView
from ..models import Car, CarCost, CarAssignment
from django.views.generic.edit import FormView, CreateView, UpdateView
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.db.models import Exists, OuterRef, Q, Count, Sum
from django.contrib.auth.mixins import LoginRequiredMixin
from accounts.models import Department, Region
from accounts.permissions import FleetManagerRequiredMixin as ManagerRequiredMixin, visible_cars
from ..forms import (
    CarImageForm,
    CarConditionForm,
    CarForm,
    CarImageFormSet,
    CarEventForm,
    CarCostForm,
)
from django import forms as dj_forms
from django.urls import reverse_lazy
from django.utils import timezone
from datetime import date
from django.utils.translation import gettext_lazy as _


class CarListView(LoginRequiredMixin, ListView):
    model = Car
    paginate_by = 50
    template_name = "fleet/car_list.html"
    context_object_name = "cars"

    def get_queryset(self):
        qs = Car.objects.exclude(status="inactive").annotate(
            maintenance_count=Count("maintenance_requests")
        ).select_related("region", "department").prefetch_related("images")
        q = (self.request.GET.get("q") or "").strip()
        sort = (self.request.GET.get("sort") or "").strip()

        statuses = [s for s in self.request.GET.getlist("status") if str(s).strip()]
        if not statuses:
            legacy_status = (self.request.GET.get("status") or "").strip()
            if legacy_status:
                statuses = [legacy_status]

        region_ids = [v for v in self.request.GET.getlist("region") if str(v).strip()]
        if not region_ids:
            legacy_region = (self.request.GET.get("region") or "").strip()
            if legacy_region:
                region_ids = [legacy_region]

        department_ids = [v for v in self.request.GET.getlist("department") if str(v).strip()]
        vehicle_types = [v for v in self.request.GET.getlist("vehicle_type") if str(v).strip()]
        brands = [v for v in self.request.GET.getlist("brand") if str(v).strip()]
        years = [v for v in self.request.GET.getlist("year") if str(v).strip()]
        features = {str(v).strip() for v in self.request.GET.getlist("feature") if str(v).strip()}
        missing = {str(v).strip() for v in self.request.GET.getlist("missing") if str(v).strip()}

        if q:
            qs = qs.filter(Q(plate_number__icontains=q) | Q(brand__icontains=q) | Q(vehicle_type__icontains=q))

        if statuses:
            s = set(statuses)
            q_status = Q()
            if "active" in s:
                q_status |= Q(status__in=["available", "assigned"])
                s.discard("active")
            if s:
                q_status |= Q(status__in=list(s))
            qs = qs.filter(q_status)

        if region_ids:
            qs = qs.filter(region_id__in=region_ids)

        if department_ids:
            qs = qs.filter(department_id__in=department_ids)

        if vehicle_types:
            qs = qs.filter(vehicle_type__in=vehicle_types)

        if brands:
            qs = qs.filter(brand__in=brands)

        if years:
            qs = qs.filter(year__in=years)

        if "has_images" in features:
            qs = qs.filter(images__isnull=False).distinct()

        if "qr_enabled" in features:
            qs = qs.filter(qr_enabled=True)

        if missing:
            q_missing = Q()
            if "no_region" in missing:
                q_missing |= Q(region__isnull=True)
            if "no_department" in missing:
                q_missing |= Q(department__isnull=True)
            if "no_driver" in missing:
                qs = qs.annotate(
                    has_open_assignment=Exists(
                        CarAssignment.objects.filter(car_id=OuterRef("pk"), end_date__isnull=True)
                    )
                )
                q_missing |= Q(has_open_assignment=False)
            if q_missing:
                qs = qs.filter(q_missing)

        if sort in {"plate_number", "brand", "vehicle_type", "year", "-year", "created_at", "-created_at"}:
            qs = qs.order_by(sort, "pk")
        else:
            qs = qs.order_by("plate_number")
        return visible_cars(self.request.user, qs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["regions"] = Region.objects.all().order_by("name")
        context["departments"] = Department.objects.filter(is_active=True).order_by("name_ar", "code")
        context["vehicle_type_options"] = list(getattr(Car, "VEHICLE_TYPE_CHOICES", []))
        context["status_options"] = list(getattr(Car, "STATUS_CHOICES", []))
        context["brand_options"] = list(
            Car.objects.exclude(status="inactive")
            .exclude(brand__isnull=True)
            .exclude(brand__exact="")
            .values_list("brand", flat=True)
            .distinct()
            .order_by("brand")
        )
        context["year_options"] = list(
            Car.objects.exclude(status="inactive")
            .values_list("year", flat=True)
            .distinct()
            .order_by("-year")
        )
        context["selected_vehicle_types"] = set(self.request.GET.getlist("vehicle_type"))
        context["selected_brands"] = set(self.request.GET.getlist("brand"))
        context["selected_years"] = set(self.request.GET.getlist("year"))
        context["selected_regions"] = set(self.request.GET.getlist("region") or ([self.request.GET.get("region")] if self.request.GET.get("region") else []))
        context["selected_departments"] = set(self.request.GET.getlist("department"))
        context["selected_statuses"] = set(self.request.GET.getlist("status") or ([self.request.GET.get("status")] if self.request.GET.get("status") else []))
        context["selected_features"] = set(self.request.GET.getlist("feature"))
        context["selected_missing"] = set(self.request.GET.getlist("missing"))
        params = self.request.GET.copy()
        params.pop("page", None)
        context["qs_without_page"] = params.urlencode()

        context["filtered_count"] = getattr(context.get("paginator"), "count", None)
        cars = list(context["cars"])
        drivers = {}
        open_assignments = (
            CarAssignment.objects.filter(car_id__in=[car.pk for car in cars], end_date__isnull=True)
            .select_related("driver__user")
            .order_by("-start_date")
        )
        for assignment in open_assignments:
            drivers.setdefault(assignment.car_id, assignment.driver)
        for car in cars:
            car.front_image = next((img for img in car.images.all() if img.position == "front"), None)
            car.current_driver = drivers.get(car.pk)
        return context

    def render_to_response(self, context, **response_kwargs):
        if (self.request.GET.get("ajax") or "").strip() == "1" or self.request.headers.get("x-requested-with") == "XMLHttpRequest":
            from django.http import JsonResponse
            from django.template.loader import render_to_string

            html = render_to_string("fleet/_car_list_results.html", context, request=self.request)
            count = context.get("filtered_count")
            if count is None:
                try:
                    count = context["paginator"].count
                except Exception:
                    count = 0
            return JsonResponse({"count": int(count or 0), "html": html})
        return super().render_to_response(context, **response_kwargs)


class CarDetailView(LoginRequiredMixin, DetailView):
    model = Car
    template_name = "fleet/car_detail.html"

    def get_queryset(self):
        qs = Car.objects.all()
        return visible_cars(self.request.user, qs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        car = self.object
        context["conditions_count"] = 0
        context["maintenance_count"] = car.maintenance_requests.count()
        today = timezone.localdate()
        maintenance_items = []
        for req in car.maintenance_requests.order_by("-created_at"):
            maintenance_items.append(
                {
                    "request": req,
                    "days_in_maintenance": req.get_days_in_maintenance(),
                    "created_date": req.created_at.date(),
                }
            )
        context["maintenance_items"] = maintenance_items
        documents = list(car.documents.order_by("expiry_date", "pk"))
        for doc in documents:
            doc.days_left = (doc.expiry_date - today).days if doc.expiry_date else None
            if doc.days_left is None:
                doc.state = "unknown"
            elif doc.days_left < 0:
                doc.state = "expired"
            elif doc.days_left <= 30:
                doc.state = "expiring"
            else:
                doc.state = "valid"
        context["documents"] = documents
        context["current_assignment"] = (
            car.assignments.select_related("driver__user").filter(end_date__isnull=True).order_by("-start_date").first()
        )
        context["assignment_history"] = list(
            car.assignments.select_related("driver__user").order_by("-start_date")[:10]
        )
        handover_events = list(
            car.events.filter(event_type="handover").order_by("-created_at")[:50]
        )
        return_events = list(
            car.events.filter(event_type="return").order_by("-created_at")[:50]
        )
        handover_rows = []
        for a in context["assignment_history"]:
            matched_handover = None
            best_handover_delta = None
            for ev in handover_events:
                if ev.odometer is None or ev.created_at is None:
                    continue
                if a.start_odometer != ev.odometer:
                    continue
                delta = abs((ev.created_at - a.start_date).total_seconds())
                if delta > 120:
                    continue
                if best_handover_delta is None or delta < best_handover_delta:
                    matched_handover = ev
                    best_handover_delta = delta

            matched_return = None
            best_return_delta = None
            if a.end_date and a.end_odometer is not None:
                for ev in return_events:
                    if ev.odometer is None or ev.created_at is None:
                        continue
                    if a.end_odometer != ev.odometer:
                        continue
                    delta = abs((ev.created_at - a.end_date).total_seconds())
                    if delta > 120:
                        continue
                    if best_return_delta is None or delta < best_return_delta:
                        matched_return = ev
                        best_return_delta = delta

            handover_rows.append({"assignment": a, "event": matched_handover, "return_event": matched_return})
        context["handover_rows"] = handover_rows
        last_handover_event = car.events.filter(event_type="handover").prefetch_related("images").first()
        context["last_handover_event"] = last_handover_event
        if last_handover_event:
            try:
                context["last_handover_condition"] = last_handover_event.condition
            except Exception:
                context["last_handover_condition"] = None
        else:
            context["last_handover_condition"] = None
        accidents_qs = car.events.filter(event_type="accident").order_by("-created_at")
        context["accidents_count"] = accidents_qs.count()
        accidents_items = []
        for ev in accidents_qs:
            try:
                condition = ev.condition
            except Exception:
                condition = None
            accidents_items.append(
                {
                    "event": ev,
                    "liability_percent": getattr(condition, "liability_percent", None),
                }
            )
        context["accidents_items"] = accidents_items
        costs = car.costs.all()
        month_start = today.replace(day=1)
        if month_start.month == 12:
            next_month = date(month_start.year + 1, 1, 1)
        else:
            next_month = date(month_start.year, month_start.month + 1, 1)
        month_costs = costs.filter(cost_date__gte=month_start, cost_date__lt=next_month)
        context["costs"] = list(costs.order_by("-cost_date", "-created_at")[:10])
        context["month_total_cost"] = month_costs.aggregate(total=Sum("amount"))["total"] or 0
        category_labels = dict(CarCost.CATEGORY_CHOICES)
        context["month_category_totals"] = [
            {
                "category": item["category"],
                "label": category_labels.get(item["category"], item["category"]),
                "total": item["total"],
            }
            for item in month_costs.values("category").annotate(total=Sum("amount")).order_by("category")
        ]
        return context


class CarMapView(LoginRequiredMixin, TemplateView):
    """Placeholder: vehicles do not report their location yet, so there is nothing to map."""

    template_name = "fleet/car_map.html"


class CarImageUploadView(ManagerRequiredMixin, FormView):
    form_class = CarImageForm
    template_name = "fleet/car_image_upload.html"

    def dispatch(self, request, *args, **kwargs):
        self.car = get_object_or_404(Car, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        instance = form.save(commit=False)
        instance.car = self.car
        instance.save()
        return redirect("fleet:car_detail", pk=self.car.pk)


class CarConditionCreateView(ManagerRequiredMixin, FormView):
    form_class = CarConditionForm
    template_name = "fleet/car_condition_create.html"

    def dispatch(self, request, *args, **kwargs):
        self.car = get_object_or_404(Car, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        if hasattr(form, "save"):
            instance = form.save(commit=False)
            instance.car = self.car
            instance.save()
        return redirect("fleet:car_detail", pk=self.car.pk)


class CarCreateView(ManagerRequiredMixin, CreateView):
    model = Car
    form_class = CarForm
    template_name = "fleet/car_form.html"

    image_positions = ["front", "left", "right", "rear", "interior"]
    image_labels = [_("Front"), _("Left"), _("Right"), _("Rear"), _("Interior")]

    def _prepare_image_formset(self, formset):
        for i, f in enumerate(formset.forms):
            if "position" in f.fields:
                f.fields["position"].widget = dj_forms.HiddenInput()
                if formset.is_bound:
                    posted_pos = formset.data.get(f.add_prefix("position"))
                    if posted_pos:
                        f.initial["position"] = posted_pos
                else:
                    if i < len(self.image_positions) and not f.initial.get("position"):
                        f.initial["position"] = self.image_positions[i]
        return formset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        formset = self._prepare_image_formset(CarImageFormSet())
        context["formset"] = formset
        context["image_form_pairs"] = list(zip(formset.forms[:5], self.image_labels))
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        formset = self._prepare_image_formset(
            CarImageFormSet(self.request.POST or None, self.request.FILES or None, instance=self.object)
        )
        if formset.is_valid():
            instances = formset.save(commit=False)
            for img in instances:
                if img.image:
                    img.car = self.object
                    img.save()
        messages.success(self.request, _("Car created successfully."))
        return response

    def get_success_url(self):
        return reverse_lazy("fleet:car_detail", kwargs={"pk": self.object.pk})


class CarUpdateView(ManagerRequiredMixin, UpdateView):
    model = Car
    form_class = CarForm
    template_name = "fleet/car_form.html"

    image_positions = ["front", "left", "right", "rear", "interior"]
    image_labels = [_("Front"), _("Left"), _("Right"), _("Rear"), _("Interior")]

    def _prepare_image_formset(self, formset):
        for i, f in enumerate(formset.forms):
            if "position" in f.fields:
                f.fields["position"].widget = dj_forms.HiddenInput()
                if formset.is_bound:
                    posted_pos = formset.data.get(f.add_prefix("position"))
                    if posted_pos:
                        f.initial["position"] = posted_pos
                else:
                    if not getattr(f.instance, "position", None) and i < len(self.image_positions):
                        f.initial["position"] = self.image_positions[i]
        return formset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        formset = self._prepare_image_formset(CarImageFormSet(instance=self.object))
        context["formset"] = formset
        context["image_form_pairs"] = list(zip(formset.forms[:5], self.image_labels))
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        formset = self._prepare_image_formset(
            CarImageFormSet(self.request.POST or None, self.request.FILES or None, instance=self.object)
        )
        if formset.is_valid():
            instances = formset.save(commit=False)
            for img in instances:
                if img.image:
                    img.car = self.object
                    img.save()
        messages.success(self.request, _("Car updated successfully."))
        return response

    def get_success_url(self):
        return reverse_lazy("fleet:car_detail", kwargs={"pk": self.object.pk})


class CarDeleteView(ManagerRequiredMixin, TemplateView):
    template_name = "fleet/car_confirm_delete.html"

    def dispatch(self, request, *args, **kwargs):
        self.car = get_object_or_404(Car, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.car.status = "inactive"
        self.car.save(update_fields=["status"])
        messages.success(request, _("Car deleted (soft) successfully."))
        return redirect("fleet:car_list")


class CarEventCreateView(ManagerRequiredMixin, FormView):
    form_class = CarEventForm

    def dispatch(self, request, *args, **kwargs):
        self.car = get_object_or_404(Car, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["car"] = self.car
        return ctx

    def form_valid(self, form):
        instance = form.save(commit=False)
        instance.car = self.car
        instance.created_by = self.request.user if self.request.user.is_authenticated else None
        instance.save()
        messages.success(self.request, _("Car event added successfully."))
        return redirect("fleet:car_detail", pk=self.car.pk)


class CarCostCreateView(ManagerRequiredMixin, FormView):
    form_class = CarCostForm
    template_name = "fleet/car_cost_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.car = get_object_or_404(Car, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["car"] = self.car
        return ctx

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields["maintenance_request"].queryset = self.car.maintenance_requests.all()
        return form

    def form_valid(self, form):
        instance = form.save(commit=False)
        instance.car = self.car
        instance.created_by = self.request.user if self.request.user.is_authenticated else None
        instance.save()
        messages.success(self.request, _("Car cost added successfully."))
        return redirect("fleet:car_detail", pk=self.car.pk)
