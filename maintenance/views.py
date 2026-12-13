from django import forms as dj_forms
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.functional import cached_property
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import DetailView, ListView, TemplateView
from django.views.generic.edit import FormView, UpdateView

from accounts.models import Department, Region
from accounts.permissions import (
    BranchMaintenanceAccessMixin,
    CentralMaintenanceAccessMixin,
    MaintenanceRequestViewAccessMixin,
    MaintenanceStaffRequiredMixin,
    is_branch_only_scope,
    is_central_only_scope,
    is_maintenance_staff,
)
from fleet.models import Car, CarAssignment

from .forms import (
    MaintenanceCompleteForm,
    MaintenanceImageForm,
    MaintenanceRejectForm,
    MaintenanceRequestEditForm,
    MaintenanceRequestForm,
)
from .models import MaintenanceImage, MaintenanceRequest
from .services import can_do, finish_car_maintenance, perform_action, start_car_maintenance


def _in_scope(user, req):
    """Central-only staff act on vehicle requests, branch-only staff on
    branch requests; everyone else on both."""
    if is_central_only_scope(user):
        return bool(req.car_id)
    if is_branch_only_scope(user):
        return bool(req.branch_id)
    return True


def _display_name(user):
    return user.get_full_name() or user.get_username()


# --- Lists ------------------------------------------------------------------

# Words typed in the search box that select a status instead of being searched.
STATUS_PHRASES = (
    ("قيد التنفيذ", "in_progress"),
    ("قيدالمتابعة", "in_progress"),
    ("in progress", "in_progress"),
    ("in_progress", "in_progress"),
    ("منتهي", "completed"),
    ("مكتمل", "completed"),
    ("completed", "completed"),
    ("جديد", "new"),
    ("new", "new"),
    ("معتمد", "approved"),
    ("approved", "approved"),
    ("مرفوض", "rejected"),
    ("rejected", "rejected"),
)


class RequestListView(ListView):
    """Shared list of vehicle or branch requests; subclasses set ``target``."""

    model = MaintenanceRequest
    paginate_by = 20
    template_name = "maintenance/request_list.html"
    target = ""  # "car" or "branch"

    def search(self, token):
        raise NotImplementedError

    @cached_property
    def filters(self):
        get = self.request.GET
        q = (get.get("q") or "").strip()
        status = (get.get("status") or "").strip()
        region = (get.get("region") or "").strip()

        if not status:
            for phrase, code in STATUS_PHRASES:
                if phrase in q.lower():
                    status = code
                    q = _without(q, phrase)
                    break
        if not region and q:
            matches = [r for r in Region.objects.all() if r.name.strip() and r.name.strip().lower() in q.lower()]
            if matches:
                best = max(matches, key=lambda r: len(r.name.strip()))
                region = str(best.pk)
                q = _without(q, best.name.strip())

        department = (get.get("department") or "").strip()
        return {
            "tokens": q.split(),
            "status": status,
            "region": region if region.isdigit() else "",
            "department": department if department.isdigit() else "",
            "include_completed": get.get("include_completed") == "1",
        }

    def get_queryset(self):
        target, filters = self.target, self.filters
        qs = (
            MaintenanceRequest.objects.filter(**{f"{target}__isnull": False})
            .select_related(target, f"{target}__region", f"{target}__department", "created_by")
            .order_by("-created_at")
        )
        if filters["status"]:
            qs = qs.filter(status=filters["status"])
        elif not filters["include_completed"]:
            qs = qs.exclude(status="completed")
        if filters["region"]:
            qs = qs.filter(**{f"{target}__region_id": filters["region"]})
        if filters["department"]:
            qs = qs.filter(**{f"{target}__department_id": filters["department"]})
        for token in filters["tokens"]:
            qs = qs.filter(self.search(token))
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        query = self.request.GET.copy()
        for key in ("page", "ajax"):
            query.pop(key, None)
        context.update(
            target=self.target,
            filters=self.filters,
            status_options=MaintenanceRequest.STATUS_CHOICES,
            regions=Region.objects.all(),
            departments=Department.objects.filter(is_active=True).order_by("name_ar"),
            qs_without_page=query.urlencode(),
        )
        drivers = self.current_drivers(context["object_list"])
        for req in context["object_list"]:
            req.days = req.get_days_in_maintenance()
            req.requester = drivers.get(req.car_id) or (_display_name(req.created_by) if req.created_by else "")
        return context

    def current_drivers(self, requests):
        return {}

    def render_to_response(self, context, **response_kwargs):
        if self.request.GET.get("ajax") == "1":
            html = render_to_string("maintenance/_request_list_results.html", context, request=self.request)
            return JsonResponse({"html": html, "count": context["paginator"].count})
        return super().render_to_response(context, **response_kwargs)


def _without(text, phrase):
    start = text.lower().index(phrase.lower())
    return f"{text[:start]} {text[start + len(phrase):]}"


class MaintenanceRequestListView(CentralMaintenanceAccessMixin, RequestListView):
    target = "car"

    def search(self, token):
        match = Q(car__plate_number__icontains=token)
        if token.isdecimal():
            return match | Q(pk=int(token))
        return match | Q(title__icontains=token) | Q(description__icontains=token)

    def current_drivers(self, requests):
        """The driver holding each car now, as the person to call."""
        assignments = (
            CarAssignment.objects.filter(car_id__in=[r.car_id for r in requests], end_date__isnull=True)
            .select_related("driver__user")
            .order_by("start_date")
        )
        return {a.car_id: str(a.driver) for a in assignments if a.driver}


class BranchMaintenanceRequestListView(BranchMaintenanceAccessMixin, RequestListView):
    target = "branch"

    def search(self, token):
        if token.isdecimal():
            return Q(pk=int(token)) | Q(branch__pk=int(token))
        return (
            Q(title__icontains=token)
            | Q(description__icontains=token)
            | Q(branch__name__icontains=token)
            | Q(branch__legal_name__icontains=token)
            | Q(branch__address__icontains=token)
        )


# --- One request ------------------------------------------------------------

class RequestScopeMixin(MaintenanceStaffRequiredMixin):
    """For pages acting on one request: ``self.req``, checked against the
    user's scope before anything is read or saved."""

    @cached_property
    def req(self):
        return get_object_or_404(
            MaintenanceRequest.objects.select_related("car", "branch"), pk=self.kwargs["pk"]
        )

    def test_func(self):
        return super().test_func() and _in_scope(self.request.user, self.req)

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            object=self.req,
            subtitle=f"#{self.req.pk} · {self.req.title} · {self.req.get_target_display()}",
            cancel_url=self.get_success_url(),
            **kwargs,
        )

    def get_success_url(self):
        return reverse("maintenance:request_detail", args=[self.req.pk])


class MaintenanceRequestDetailView(MaintenanceRequestViewAccessMixin, DetailView):
    queryset = MaintenanceRequest.objects.select_related(
        "car__region", "car__department", "branch__region", "branch__department",
        "created_by", "approved_by", "rejected_by",
    )
    template_name = "maintenance/request_detail.html"

    def test_func(self):
        return super().test_func() and _in_scope(self.request.user, self.get_object())

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        req = self.object
        can_act = is_maintenance_staff(self.request.user)
        context.update(
            days_in_maintenance=req.get_days_in_maintenance(),
            target=req.car or req.branch,
            log=req.audit_logs.select_related("performed_by"),
            can_act=can_act,
            can_approve=can_act and can_do(req, "approve"),
            can_reject=can_act and can_do(req, "reject"),
            can_complete=can_act and can_do(req, "complete"),
            can_reopen=can_act and can_do(req, "reopen"),
        )
        if req.car_id:
            assignment = req.car.assignments.filter(end_date__isnull=True).select_related("driver__user").first()
            context["driver"] = assignment.driver if assignment else None
        return context


class MaintenanceRequestReportView(MaintenanceStaffRequiredMixin, DetailView):
    model = MaintenanceRequest
    template_name = "maintenance/request_report.html"

    def test_func(self):
        return super().test_func() and _in_scope(self.request.user, self.get_object())

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        req = self.object
        ctx["days_in_maintenance"] = req.get_days_in_maintenance()
        assignment = None
        if req.car_id:
            assignment = (
                CarAssignment.objects.filter(car=req.car, end_date__isnull=True)
                .select_related("driver__user", "driver__department", "car__region", "car__department")
                .order_by("-start_date")
                .first()
            )
        ctx["driver_assignment"] = assignment
        ctx["driver"] = assignment.driver if assignment else None
        return ctx


class MaintenanceRequestCreateView(MaintenanceStaffRequiredMixin, FormView):
    form_class = MaintenanceRequestForm
    template_name = "maintenance/request_create.html"
    car = None

    def dispatch(self, request, *args, **kwargs):
        if is_branch_only_scope(request.user):
            return HttpResponseForbidden(
                "Access denied: your account cannot create central car maintenance requests."
            )
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        if self.car:
            cancel_url = reverse("fleet:car_detail", args=[self.car.pk])
        else:
            cancel_url = reverse("maintenance:request_list")
        return super().get_context_data(car=self.car, cancel_url=cancel_url, **kwargs)

    @transaction.atomic
    def form_valid(self, form):
        req = form.save(commit=False)
        req.created_by = self.request.user
        req.save()
        for image in form.cleaned_data["images"]:
            MaintenanceImage.objects.create(request=req, image=image)
        start_car_maintenance(req)
        return redirect("maintenance:request_detail", pk=req.pk)


class MaintenanceRequestCreateForCarView(MaintenanceRequestCreateView):
    def dispatch(self, request, *args, **kwargs):
        self.car = get_object_or_404(Car, pk=kwargs["car_pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields["car"].queryset = Car.objects.filter(pk=self.car.pk)
        form.fields["car"].initial = self.car.pk
        form.fields["car"].widget = dj_forms.HiddenInput()
        return form


class MaintenanceRequestUpdateView(RequestScopeMixin, UpdateView):
    form_class = MaintenanceRequestEditForm
    template_name = "maintenance/request_edit.html"

    def get_object(self, queryset=None):
        return self.req

    @transaction.atomic
    def form_valid(self, form):
        req = form.save(commit=False)
        new_status = req.status
        if "status" in form.changed_data:
            # The form already put the new status on the object: start again
            # from the old one, so the change is logged like any other action.
            req.status = form.initial["status"]
            perform_action(req, self._action_for(req.status, new_status), self.request.user, status=new_status)
        else:
            req.save()
        created_at = form.cleaned_data.get("created_at")
        if created_at:
            MaintenanceRequest.objects.filter(pk=req.pk).update(created_at=created_at)
        return redirect(self.get_success_url())

    @staticmethod
    def _action_for(old, new):
        if new in MaintenanceRequest.CLOSED_STATUSES:
            return {"completed": "complete", "rejected": "reject"}[new]
        if old in MaintenanceRequest.CLOSED_STATUSES or new == "new":
            return "reopen"
        return "approve" if old == "new" else "start"


class MaintenanceRequestDeleteView(RequestScopeMixin, TemplateView):
    template_name = "maintenance/request_delete.html"

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        list_name = "request_list" if self.req.car_id else "branch_request_list"
        finish_car_maintenance(self.req)
        self.req.delete()
        messages.success(request, _("The request was deleted."))
        return redirect(f"maintenance:{list_name}")


class MaintenanceRequestApproveView(RequestScopeMixin, View):
    def post(self, request, *args, **kwargs):
        if can_do(self.req, "approve"):
            perform_action(self.req, "approve", request.user)
            messages.success(request, _("The request was approved."))
        else:
            messages.error(request, _("This request was already handled."))
        return redirect(self.get_success_url())


class MaintenanceRequestRejectView(RequestScopeMixin, FormView):
    form_class = MaintenanceRejectForm
    template_name = "maintenance/request_reject.html"

    def form_valid(self, form):
        if can_do(self.req, "reject"):
            perform_action(self.req, "reject", self.request.user, notes=form.cleaned_data["reason"])
            messages.success(self.request, _("The request was rejected."))
        else:
            messages.error(self.request, _("This request was already handled."))
        return redirect(self.get_success_url())


class MaintenanceRequestCompleteView(RequestScopeMixin, FormView):
    """Complete a request, or correct the details of a completed one."""

    form_class = MaintenanceCompleteForm
    template_name = "maintenance/request_complete.html"

    def get_initial(self):
        return {"completion_comment": self.req.completion_comment, "completed_at": self.req.completed_at}

    @transaction.atomic
    def form_valid(self, form):
        req = self.req
        comment = form.cleaned_data["completion_comment"]
        completed_at = form.cleaned_data["completed_at"]
        if req.status == "completed":
            req.completion_comment = comment
            req.completed_at = completed_at or req.completed_at
            req.save(update_fields=["completed_at", "completion_comment"])
        else:
            perform_action(req, "complete", self.request.user, notes=comment, at=completed_at)
            messages.success(self.request, _("The request was completed."))
        for image in form.cleaned_data["images"]:
            MaintenanceImage.objects.create(request=req, image=image)
        return redirect(self.get_success_url())


class MaintenanceRequestReopenView(RequestScopeMixin, TemplateView):
    template_name = "maintenance/request_reopen.html"

    def post(self, request, *args, **kwargs):
        if can_do(self.req, "reopen"):
            perform_action(self.req, "reopen", request.user)
            messages.success(request, _("The request was reopened."))
        return redirect(self.get_success_url())


class MaintenanceRequestCompletionDeleteView(RequestScopeMixin, TemplateView):
    """Reopen, and also remove the photos added with the completion."""

    template_name = "maintenance/request_completion_delete.html"

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        if self.req.status == "completed":
            if self.req.completed_at:
                self.req.images.filter(created_at__gte=self.req.completed_at).delete()
            perform_action(self.req, "reopen", request.user)
            messages.success(request, _("The request was reopened."))
        return redirect(self.get_success_url())


# --- Photos -----------------------------------------------------------------

class MaintenanceImageUploadView(RequestScopeMixin, FormView):
    form_class = MaintenanceImageForm
    template_name = "maintenance/image_upload.html"

    def form_valid(self, form):
        form.instance.request = self.req
        form.save()
        return redirect(self.get_success_url())


class MaintenanceImageDeleteView(RequestScopeMixin, TemplateView):
    template_name = "maintenance/image_delete.html"

    @cached_property
    def image(self):
        return get_object_or_404(MaintenanceImage, pk=self.kwargs["pk"])

    @cached_property
    def req(self):
        return self.image.request

    def post(self, request, *args, **kwargs):
        self.image.delete()
        return redirect(self.get_success_url())
