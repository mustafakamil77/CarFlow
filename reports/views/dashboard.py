import logging
from datetime import datetime, timedelta
from django.utils import timezone
from django.core.cache import cache
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.views.generic import TemplateView
from accounts.models import Region
from accounts.permissions import FleetManagerRequiredMixin, is_fleet_manager
from django.urls import reverse
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext_lazy as _
from fleet.models import Car, CarAssignment
from fuel.models import FuelLog
from maintenance.models import MaintenanceRequest
from staff.models import Employee, LeaveRequest
from django.contrib.auth import get_user_model
from ..models import VehicleInspection
from pending_requests.models import PendingMileageReport
logger = logging.getLogger(__name__)
from django.http import JsonResponse
from django.views import View
from pending_requests.models import PendingMaintenanceReport


def _build_monthly_mileage_report_context():
    today = timezone.localdate()
    month_start = today.replace(day=1)
    if month_start.month == 12:
        next_month_start = month_start.replace(year=month_start.year + 1, month=1, day=1)
    else:
        next_month_start = month_start.replace(month=month_start.month + 1, day=1)

    cars = list(
        Car.objects.exclude(status="inactive")
        .select_related("region", "department")
        .order_by("plate_number")
    )
    car_ids = [c.id for c in cars]

    open_assignments = (
        CarAssignment.objects.filter(car_id__in=car_ids, end_date__isnull=True)
        .select_related("driver__user", "car")
        .order_by("-start_date")
    )
    assignment_by_car = {}
    for a in open_assignments:
        if a.car_id not in assignment_by_car:
            assignment_by_car[a.car_id] = a

    monthly_reports = list(
        PendingMileageReport.objects.filter(submitted_at__gte=month_start, submitted_at__lt=next_month_start)
        .select_related("car")
        .order_by("-submitted_at")
    )
    latest_report_by_car = {}
    for r in monthly_reports:
        if r.car_id not in latest_report_by_car:
            latest_report_by_car[r.car_id] = r

    sent_items = []
    not_sent_items = []
    for c in cars:
        a = assignment_by_car.get(c.id)
        driver_name = "-"
        driver_phone = "-"
        if a and a.driver:
            if a.driver.user_id:
                driver_name = (a.driver.user.get_full_name() or a.driver.user.username or "-").strip() or "-"
            else:
                driver_name = f"{(a.driver.first_name or '').strip()} {(a.driver.last_name or '').strip()}".strip() or "-"
            driver_phone = (a.driver.phone or "").strip() or "-"

        r = latest_report_by_car.get(c.id)
        row = {
            "car": c,
            "driver_name": driver_name,
            "driver_phone": driver_phone,
        }
        if r:
            row["mileage"] = r.mileage
            row["submitted_at"] = r.submitted_at
            row["status"] = r.status
            sent_items.append(row)
        else:
            not_sent_items.append(row)

    return {
        "mileage_month_start": month_start,
        "mileage_month_end": next_month_start - timedelta(days=1),
        "mileage_sent_items": sent_items,
        "mileage_not_sent_items": not_sent_items,
        "mileage_sent_count": len(sent_items),
        "mileage_not_sent_count": len(not_sent_items),
    }


STATUS_COLORS = {
    # car status -> (bar colour, number colour)
    "available": ("bg-green-600", "text-green-700"),
    "assigned": ("bg-accent", "text-accent"),
    "maintenance": ("bg-amber-500", "text-amber-700"),
    "inactive": ("bg-slate-400", "text-slate-600"),
}

BADGES = {
    "pending": "bg-amber-100 text-amber-900",
    "approved": "bg-green-100 text-green-900",
    "rejected": "bg-red-100 text-red-900",
    "completed": "bg-sky-100 text-sky-900",
}


def _activity_rows(activity):
    type_labels = {
        "inspection": _("Inspection"),
        "pending_mileage": _("Odometer reading"),
        "pending_maintenance": _("Maintenance report"),
    }
    status_labels = {
        **dict(PendingMileageReport.STATUS_CHOICES),
        "completed": _("Completed"),
    }
    rows = []
    for item in activity:
        if item["type"].startswith("pending_") and item.get("meta", {}).get("id"):
            url = reverse(
                "pending_requests:request_detail",
                kwargs={"request_type": item["type"].removeprefix("pending_"), "pk": item["meta"]["id"]},
            )
        elif item.get("car_id"):
            url = reverse("fleet:car_detail", args=[item["car_id"]])
        else:
            url = ""
        rows.append(
            {
                "type": item["type"],
                "type_label": type_labels.get(item["type"], item["type"]),
                "status": item["status"],
                "status_label": status_labels.get(item["status"], item["status"]),
                "badge": BADGES.get(item["status"], "bg-slate-100 text-slate-800"),
                "plate": item.get("plate") or "",
                "created_at": parse_datetime(item["created_at"]),
                "url": url,
            }
        )
    return rows


def _alerts(alerts):
    texts = {
        "old_pending_mileage": (
            _("Odometer readings waiting over a day"),
            "pending_requests:request_list",
        ),
        "old_pending_maintenance": (
            _("Maintenance reports waiting over a day"),
            "pending_requests:request_list",
        ),
        "cars_in_maintenance": (_("Vehicles in maintenance"), "maintenance:request_list"),
        "leave_pending": (_("Leave requests to review"), "staff:leave_admin"),
    }
    rows = []
    for alert in alerts:
        title, url_name = texts.get(alert["code"], (alert["code"], ""))
        rows.append(
            {
                "level": alert["level"],
                "title": title,
                "count": alert["value"],
                "url": reverse(url_name) if url_name else "",
            }
        )
    return rows


def _mileage_this_month():
    month_start = timezone.localdate().replace(day=1)
    active = Car.objects.exclude(status="inactive")
    total = active.count()
    sent = (
        PendingMileageReport.objects.filter(submitted_at__date__gte=month_start, car__in=active)
        .values("car")
        .distinct()
        .count()
    )
    return {"total": total, "sent": sent, "missing": max(total - sent, 0),
            "percent": round(sent * 100 / total) if total else 0}


class DashboardView(TemplateView):
    """Home page: fleet analytics for fleet managers, a start page for everyone else."""

    def get_template_names(self):
        if is_fleet_manager(self.request.user):
            return ["reports/dashboard.html"]
        return ["reports/home.html"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if not is_fleet_manager(self.request.user):
            return context

        data = _build_dashboard_analytics()
        k = data["kpis"]
        by_status = k["cars_by_status"]
        cars_total = k["cars_total"]
        maintenance = k["maintenance_by_status"]

        context["kpis"] = {
            "cars_total": cars_total,
            "regions": Region.objects.count(),
            "available": by_status.get("available", 0),
            "available_percent": round(by_status.get("available", 0) * 100 / cars_total) if cars_total else 0,
            "maintenance_open": sum(maintenance.get(s, 0) for s in ("new", "approved", "in_progress")),
            "maintenance_new": maintenance.get("new", 0),
            "maintenance_in_progress": maintenance.get("in_progress", 0),
            "pending_total": k["pending_total"],
            "pending_maintenance": k["pending_maintenance"],
            "pending_mileage": k["pending_mileage"],
        }
        context["fleet_status"] = [
            {
                "key": key,
                "label": label,
                "count": by_status.get(key, 0),
                "bar": STATUS_COLORS[key][0],
            }
            for key, label in Car.STATUS_CHOICES
        ]
        context["mileage"] = _mileage_this_month()
        context["alerts"] = _alerts(data["alerts"])
        context["activity"] = _activity_rows(data["activity"])
        context["generated_at"] = parse_datetime(data["meta"]["generated_at"])
        context["charts"] = data["charts"]
        context["chart_labels"] = {
            "inspections": str(_("Inspections")),
            "cost": str(_("Cost")),
            "liters": str(_("Litres")),
            "empty": str(_("No data yet.")),
        }
        context["regions"] = Region.objects.all()
        return context


class MileageMonthlyReportView(FleetManagerRequiredMixin, TemplateView):
    template_name = "reports/mileage_monthly_report.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(_build_monthly_mileage_report_context())
        return ctx


def _build_dashboard_analytics():
    cache_key = "dashboard:analytics:v1"
    cached = cache.get(cache_key)
    if cached:
        return cached

    now = timezone.now()
    User = get_user_model()

    cars_total = Car.objects.count()
    cars_by_status_qs = Car.objects.values("status").annotate(c=Count("id"))
    cars_by_status = {row["status"]: row["c"] for row in cars_by_status_qs}

    users_total = User.objects.count()
    employees_total = Employee.objects.count()
    drivers_total = Employee.objects.filter(role="driver").count()

    pending_mileage = PendingMileageReport.objects.filter(status="pending").count()
    pending_maintenance = PendingMaintenanceReport.objects.filter(status="pending").count()
    pending_total = pending_mileage + pending_maintenance

    maintenance_by_status_qs = MaintenanceRequest.objects.values("status").annotate(c=Count("id"))
    maintenance_by_status = {row["status"]: row["c"] for row in maintenance_by_status_qs}

    leave_pending = LeaveRequest.objects.filter(status="pending").count()

    start_14 = (now - timedelta(days=13)).date()
    inspections_series_qs = (
        VehicleInspection.objects.filter(created_at__date__gte=start_14)
        .annotate(d=TruncDate("created_at"))
        .values("d")
        .annotate(c=Count("id"))
        .order_by("d")
    )
    inspections_series_map = {}
    for row in inspections_series_qs:
        d = row["d"]
        if isinstance(d, datetime):
            d = d.date()
        inspections_series_map[d.isoformat()] = row["c"]
    inspections_labels = [(start_14 + timedelta(days=i)).isoformat() for i in range(14)]
    inspections_values = [int(inspections_series_map.get(day, 0)) for day in inspections_labels]

    start_6m = (now - timedelta(days=183)).date()
    fuel_month_qs = (
        FuelLog.objects.filter(created_at__date__gte=start_6m)
        .annotate(m=TruncMonth("created_at"))
        .values("m")
        .annotate(total_cost=Sum("price"), total_liters=Sum("liters"))
        .order_by("m")
    )
    fuel_month_labels = []
    fuel_month_cost = []
    fuel_month_liters = []
    for row in fuel_month_qs:
        if not row["m"]:
            continue
        fuel_month_labels.append(row["m"].strftime("%Y-%m"))
        fuel_month_cost.append(float(row["total_cost"] or 0))
        fuel_month_liters.append(float(row["total_liters"] or 0))

    top_cost_qs = (
        FuelLog.objects.values("car__plate_number")
        .annotate(total_cost=Sum("price"))
        .order_by("-total_cost")[:10]
    )
    top_cost_labels = [row["car__plate_number"] for row in top_cost_qs]
    top_cost_values = [float(row["total_cost"] or 0) for row in top_cost_qs]

    recent_activity = []
    for ins in VehicleInspection.objects.select_related("vehicle").order_by("-created_at")[:10]:
        recent_activity.append(
            {
                "type": "inspection",
                "status": "completed",
                "plate": ins.vehicle.plate_number if ins.vehicle else "",
                "car_id": ins.vehicle_id,
                "created_at": ins.created_at.isoformat(),
                "meta": {"mileage": ins.mileage},
            }
        )

    for req in PendingMileageReport.objects.select_related("car").order_by("-submitted_at")[:10]:
        recent_activity.append(
            {
                "type": "pending_mileage",
                "status": req.status,
                "plate": req.car.plate_number if req.car else "",
                "car_id": req.car_id,
                "created_at": req.submitted_at.isoformat(),
                "meta": {"id": req.id, "mileage": req.mileage},
            }
        )

    for req in PendingMaintenanceReport.objects.select_related("car").order_by("-submitted_at")[:10]:
        recent_activity.append(
            {
                "type": "pending_maintenance",
                "status": req.status,
                "plate": req.car.plate_number if req.car else "",
                "car_id": req.car_id,
                "created_at": req.submitted_at.isoformat(),
                "meta": {"id": req.id, "title": req.title},
            }
        )

    recent_activity.sort(key=lambda x: x["created_at"], reverse=True)
    recent_activity = recent_activity[:25]

    alerts = []
    old_cutoff = now - timedelta(hours=24)
    old_pending_mileage = PendingMileageReport.objects.filter(status="pending", submitted_at__lt=old_cutoff).count()
    old_pending_maintenance = PendingMaintenanceReport.objects.filter(status="pending", submitted_at__lt=old_cutoff).count()
    if old_pending_mileage:
        alerts.append({"level": "warning", "code": "old_pending_mileage", "value": old_pending_mileage})
    if old_pending_maintenance:
        alerts.append({"level": "warning", "code": "old_pending_maintenance", "value": old_pending_maintenance})
    if cars_by_status.get("maintenance"):
        alerts.append({"level": "info", "code": "cars_in_maintenance", "value": cars_by_status.get("maintenance")})
    if leave_pending:
        alerts.append({"level": "info", "code": "leave_pending", "value": leave_pending})

    payload = {
        "meta": {"generated_at": now.isoformat()},
        "kpis": {
            "cars_total": cars_total,
            "cars_by_status": cars_by_status,
            "users_total": users_total,
            "employees_total": employees_total,
            "drivers_total": drivers_total,
            "pending_total": pending_total,
            "pending_mileage": pending_mileage,
            "pending_maintenance": pending_maintenance,
            "maintenance_by_status": maintenance_by_status,
            "leave_pending": leave_pending,
        },
        "charts": {
            "inspections_14d": {"labels": inspections_labels, "values": inspections_values},
            "fuel_6m": {"labels": fuel_month_labels, "cost": fuel_month_cost, "liters": fuel_month_liters},
            "fuel_top_cost": {"labels": top_cost_labels, "values": top_cost_values},
            "cars_status": {"labels": list(cars_by_status.keys()), "values": list(cars_by_status.values())},
        },
        "activity": recent_activity,
        "alerts": alerts,
    }
    cache.set(cache_key, payload, 10)
    return payload


class DashboardAnalyticsApiView(FleetManagerRequiredMixin, View):
    def get(self, request):
        return JsonResponse(_build_dashboard_analytics())
