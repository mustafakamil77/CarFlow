from django.views.generic import ListView, DetailView, TemplateView, View
from ..models import Branch, BranchDocument
from django.views.generic.edit import FormView, CreateView, UpdateView
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.db.models import Q, Count
from django.contrib.auth.mixins import LoginRequiredMixin
from accounts.models import Department, Region
from accounts.permissions import FleetManagerRequiredMixin as ManagerRequiredMixin
from ..forms import (
    BranchForm,
    BranchDocumentForm,
)
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class BranchListView(LoginRequiredMixin, ListView):
    model = Branch
    paginate_by = 50
    template_name = "fleet/branch_list.html"
    context_object_name = "branches"

    def get_queryset(self):
        qs = (
            Branch.objects.filter(is_active=True)
            .select_related("region", "department", "manager", "manager__user")
            .annotate(maintenance_count=Count("maintenance_requests"))
            .order_by("name")
        )
        q = (self.request.GET.get("q") or "").strip()
        region_ids = [v for v in self.request.GET.getlist("region") if str(v).strip()]
        department_ids = [v for v in self.request.GET.getlist("department") if str(v).strip()]
        features = {str(v).strip() for v in self.request.GET.getlist("feature") if str(v).strip()}

        if q:
            qs = qs.filter(
                Q(name__icontains=q)
                | Q(legal_name__icontains=q)
                | Q(address__icontains=q)
                | Q(contact_phone__icontains=q)
                | Q(contact_email__icontains=q)
                | Q(manager__first_name__icontains=q)
                | Q(manager__last_name__icontains=q)
                | Q(manager__user__username__icontains=q)
                | Q(manager__user__first_name__icontains=q)
                | Q(manager__user__last_name__icontains=q)
            )

        if region_ids:
            qs = qs.filter(region_id__in=region_ids)

        if department_ids:
            qs = qs.filter(department_id__in=department_ids)

        if "qr_enabled" in features:
            qs = qs.filter(qr_enabled=True)

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["regions"] = Region.objects.all().order_by("name")
        context["departments"] = Department.objects.filter(is_active=True).order_by("name_ar", "code")
        context["selected_regions"] = set(self.request.GET.getlist("region"))
        context["selected_departments"] = set(self.request.GET.getlist("department"))
        context["selected_features"] = set(self.request.GET.getlist("feature"))
        params = self.request.GET.copy()
        params.pop("page", None)
        context["qs_without_page"] = params.urlencode()
        context["filtered_count"] = getattr(context.get("paginator"), "count", None)
        return context

    def render_to_response(self, context, **response_kwargs):
        if (self.request.GET.get("ajax") or "").strip() == "1" or self.request.headers.get("x-requested-with") == "XMLHttpRequest":
            from django.http import JsonResponse
            from django.template.loader import render_to_string

            html = render_to_string("fleet/_branch_list_results.html", context, request=self.request)
            count = context.get("filtered_count")
            if count is None:
                try:
                    count = context["paginator"].count
                except Exception:
                    count = 0
            return JsonResponse({"count": int(count or 0), "html": html})
        return super().render_to_response(context, **response_kwargs)


class BranchDetailView(LoginRequiredMixin, DetailView):
    model = Branch
    template_name = "fleet/branch_detail.html"

    def get_queryset(self):
        return Branch.objects.select_related("region", "department", "manager", "manager__user").all()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        branch = self.object
        context["maintenance_count"] = branch.maintenance_requests.count()
        today = timezone.localdate()
        maintenance_items = []
        for req in branch.maintenance_requests.order_by("-created_at")[:5]:
            start_date = req.created_at.date()
            end_date = req.updated_at.date() if req.status == "completed" else today
            days = (end_date - start_date).days + 1
            maintenance_items.append(
                {
                    "request": req,
                    "days_in_maintenance": days,
                    "created_date": req.created_at.date(),
                }
            )
        context["maintenance_items"] = maintenance_items
        context["documents"] = branch.documents.order_by("-created_at")
        return context


class BranchCreateView(ManagerRequiredMixin, CreateView):
    model = Branch
    form_class = BranchForm
    template_name = "fleet/branch_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, _("Branch created successfully."))
        return response

    def get_success_url(self):
        return reverse_lazy("fleet:branch_detail", kwargs={"pk": self.object.pk})


class BranchUpdateView(ManagerRequiredMixin, UpdateView):
    model = Branch
    form_class = BranchForm
    template_name = "fleet/branch_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, _("Branch updated successfully."))
        return response

    def get_success_url(self):
        return reverse_lazy("fleet:branch_detail", kwargs={"pk": self.object.pk})


class BranchDeleteView(ManagerRequiredMixin, TemplateView):
    template_name = "fleet/branch_confirm_delete.html"

    def dispatch(self, request, *args, **kwargs):
        self.branch = get_object_or_404(Branch, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.branch.is_active = False
        self.branch.save(update_fields=["is_active"])
        messages.success(request, _("Branch deleted (soft) successfully."))
        return redirect("fleet:branch_list")


class BranchDocumentCreateView(ManagerRequiredMixin, FormView):
    form_class = BranchDocumentForm
    template_name = "fleet/branch_document_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.branch = get_object_or_404(Branch, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["branch"] = self.branch
        ctx["document"] = None
        return ctx

    def form_valid(self, form):
        instance = form.save(commit=False)
        instance.branch = self.branch
        instance.save()
        messages.success(self.request, _("Branch document added successfully."))
        return redirect("fleet:branch_detail", pk=self.branch.pk)


class BranchDocumentDetailView(LoginRequiredMixin, TemplateView):
    template_name = "fleet/branch_document_detail.html"

    def dispatch(self, request, *args, **kwargs):
        self.branch = get_object_or_404(Branch, pk=kwargs["branch_pk"])
        self.document = get_object_or_404(BranchDocument, pk=kwargs["doc_pk"], branch=self.branch)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["branch"] = self.branch
        ctx["document"] = self.document
        return ctx


class BranchDocumentUpdateView(ManagerRequiredMixin, FormView):
    form_class = BranchDocumentForm
    template_name = "fleet/branch_document_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.branch = get_object_or_404(Branch, pk=kwargs["branch_pk"])
        self.document = get_object_or_404(BranchDocument, pk=kwargs["doc_pk"], branch=self.branch)
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.document
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["branch"] = self.branch
        ctx["document"] = self.document
        return ctx

    def form_valid(self, form):
        form.save()
        messages.success(self.request, _("Branch document updated successfully."))
        return redirect("fleet:branch_detail", pk=self.branch.pk)


class BranchDocumentDeleteView(ManagerRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        branch = get_object_or_404(Branch, pk=kwargs["branch_pk"])
        document = get_object_or_404(BranchDocument, pk=kwargs["doc_pk"], branch=branch)
        document.delete()
        messages.success(request, _("Branch document deleted successfully."))
        return redirect("fleet:branch_detail", pk=branch.pk)
