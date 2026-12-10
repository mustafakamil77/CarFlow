import logging
from io import BytesIO
from django.utils import timezone
from django.http import HttpResponse
from django.shortcuts import redirect
from django.views.generic import TemplateView
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle
from accounts.permissions import CarMaintenanceReportAccessMixin
from fleet.models import Car
from maintenance.models import MaintenanceRequest
from ..forms import CarMaintenanceReportForm
logger = logging.getLogger(__name__)

from .pdf_utils import (
    ArabicPdfFontConfigurationError,
    _canvas_rtl_text,
    _get_pdf_font_family,
    _rtl_col_widths,
    _rtl_paragraph,
    _rtl_table_matrix,
)


def _detect_maintenance_category(req):
    text = f"{req.title or ''} {req.description or ''}".lower()
    rules = [
        ("oil", "تغيير الزيت", ["oil", "زيت", "فلتر", "filter", "lubric"]),
        ("brakes", "فحص الفرامل", ["brake", "فرامل", "brakes", "هوبات", "pads"]),
        ("engine", "فحص المحرك", ["engine", "محرك", "مكينة", "حرارة", "coolant"]),
        ("repair", "أعمال التصليح", ["repair", "اصلاح", "تصليح", "ورشة", "fix", "broken", "عطل"]),
    ]
    for key, label, keywords in rules:
        if any(word in text for word in keywords):
            return key, label
    return "other", "صيانة عامة"


def _schedule_state_label(req):
    state = req.get_schedule_state()
    mapping = {
        "completed": "مكتملة",
        "in_progress": "قيد التنفيذ",
        "scheduled": "مجدولة",
    }
    return state, mapping.get(state, req.get_status_display())


def _build_car_maintenance_report_data(selected_car):
    if not selected_car:
        return {
            "maintenance_rows": [],
            "maintenance_count": 0,
            "summary": {
                "completed_count": 0,
                "in_progress_count": 0,
                "scheduled_count": 0,
                "completion_rate": 0.0,
                "total_images": 0,
                "total_cost_entries": 0,
                "total_cost_amount": 0.0,
            },
            "category_summary": [],
        }

    requests_qs = (
        MaintenanceRequest.objects.filter(car=selected_car)
        .select_related("created_by", "car", "car__region", "car__department")
        .prefetch_related("images", "costs")
        .order_by("-created_at")
    )

    rows = []
    summary = {
        "completed_count": 0,
        "in_progress_count": 0,
        "scheduled_count": 0,
        "total_images": 0,
        "total_cost_entries": 0,
        "total_cost_amount": 0.0,
    }
    category_totals = {
        "oil": {"label": "تغيير الزيت", "count": 0},
        "brakes": {"label": "فحص الفرامل", "count": 0},
        "engine": {"label": "فحص المحرك", "count": 0},
        "repair": {"label": "أعمال التصليح", "count": 0},
        "other": {"label": "صيانة عامة", "count": 0},
    }

    for req in requests_qs:
        category_key, category_label = _detect_maintenance_category(req)
        state_key, state_label = _schedule_state_label(req)
        image_count = req.images.count()
        costs = list(req.costs.all())
        cost_amount = float(sum((c.amount or 0) for c in costs))
        work_parts = []
        for cost in costs[:3]:
            piece = (cost.description or cost.get_category_display() or "").strip()
            if piece:
                work_parts.append(piece)
        work_summary = " | ".join(work_parts) if work_parts else (req.description or "")

        rows.append(
            {
                "request": req,
                "days_in_maintenance": req.get_days_in_maintenance(),
                "images_count": image_count,
                "costs_count": len(costs),
                "cost_amount": cost_amount,
                "category_key": category_key,
                "category_label": category_label,
                "state_key": state_key,
                "state_label": state_label,
                "work_summary": work_summary,
            }
        )

        if state_key == "completed":
            summary["completed_count"] += 1
        elif state_key == "in_progress":
            summary["in_progress_count"] += 1
        else:
            summary["scheduled_count"] += 1

        summary["total_images"] += image_count
        summary["total_cost_entries"] += len(costs)
        summary["total_cost_amount"] += cost_amount
        category_totals[category_key]["count"] += 1

    total = len(rows)
    summary["completion_rate"] = round((summary["completed_count"] / total) * 100, 1) if total else 0.0
    category_summary = [category_totals[key] for key in ["oil", "brakes", "engine", "repair", "other"]]

    return {
        "maintenance_rows": rows,
        "maintenance_count": total,
        "summary": summary,
        "category_summary": category_summary,
    }


class CarMaintenanceReportView(CarMaintenanceReportAccessMixin, TemplateView):
    template_name = "reports/car_maintenance_report.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        car_qs = Car.objects.exclude(status="inactive").select_related("region", "department").order_by("plate_number")
        selected_car = None
        car_param = (self.request.GET.get("car") or "").strip()
        if car_param.isdigit():
            selected_car = car_qs.filter(pk=int(car_param)).first()

        form = CarMaintenanceReportForm(initial={"car": selected_car.pk if selected_car else None})
        form.fields["car"].queryset = car_qs
        ctx["form"] = form
        ctx["report_cars"] = list(car_qs)
        ctx["selected_car"] = selected_car
        ctx.update(_build_car_maintenance_report_data(selected_car))
        return ctx


class CarMaintenanceReportPdfView(CarMaintenanceReportAccessMixin, TemplateView):
    def get(self, request, *args, **kwargs):
        car_qs = Car.objects.exclude(status="inactive").select_related("region", "department").order_by("plate_number")
        car_param = (request.GET.get("car") or "").strip()
        selected_car = car_qs.filter(pk=int(car_param)).first() if car_param.isdigit() else None
        if not selected_car:
            return redirect("reports:car_maintenance_report")
        try:
            report_data = _build_car_maintenance_report_data(selected_car)
            summary = report_data["summary"]
            rows = report_data["maintenance_rows"]
            category_summary = report_data["category_summary"]

            response = HttpResponse(content_type="application/pdf")
            filename = f'car_maintenance_history_{selected_car.plate_number}.pdf'
            response["Content-Disposition"] = f'inline; filename="{filename}"'

            buffer = BytesIO()
            doc = SimpleDocTemplate(
                buffer,
                pagesize=A4,
                leftMargin=28,
                rightMargin=28,
                topMargin=28,
                bottomMargin=28,
                title=f"سجل صيانة السيارة - {selected_car.plate_number}",
            )
            font_family = _get_pdf_font_family()
            styles = getSampleStyleSheet()
            title_style = ParagraphStyle(
                "CarFlowTitle",
                parent=styles["Heading1"],
                fontName=font_family["bold"],
                fontSize=16,
                leading=20,
                textColor=colors.HexColor("#111827"),
                spaceAfter=8,
                alignment=2,
            )
            heading_style = ParagraphStyle(
                "CarFlowHeading",
                parent=styles["Heading2"],
                fontName=font_family["bold"],
                fontSize=11,
                leading=14,
                textColor=colors.HexColor("#1f2937"),
                spaceAfter=6,
                alignment=2,
            )
            body_style = ParagraphStyle(
                "CarFlowBody",
                parent=styles["BodyText"],
                fontName=font_family["regular"],
                fontSize=8.5,
                leading=11,
                textColor=colors.HexColor("#374151"),
                alignment=2,
            )
            small_style = ParagraphStyle(
                "CarFlowSmall",
                parent=body_style,
                fontName=font_family["regular"],
                fontSize=7.5,
                leading=10,
            )
            italic_style = ParagraphStyle(
                "CarFlowItalic",
                parent=body_style,
                fontName=font_family["italic"],
                fontSize=8,
                leading=10,
                textColor=colors.HexColor("#4b5563"),
            )
            table_label_style = ParagraphStyle(
                "CarFlowTableLabel",
                parent=body_style,
                fontName=font_family["bold"],
                fontSize=8.2,
                leading=10,
                alignment=2,
            )
            table_value_style = ParagraphStyle(
                "CarFlowTableValue",
                parent=body_style,
                fontName=font_family["regular"],
                fontSize=8.2,
                leading=10,
                alignment=2,
            )
            table_header_style = ParagraphStyle(
                "CarFlowTableHeader",
                parent=body_style,
                fontName=font_family["bold"],
                fontSize=7.8,
                leading=10,
                alignment=2,
            )
            note_style = ParagraphStyle(
                "CarFlowNote",
                parent=body_style,
                fontName=font_family["regular"],
                fontSize=7.6,
                leading=9.5,
                alignment=2,
            )

            story = []
            story.append(_rtl_paragraph("التقرير الشامل لسجل صيانة السيارة", title_style))
            story.append(_rtl_paragraph(f"تاريخ إنشاء التقرير: {timezone.localtime().strftime('%Y-%m-%d %H:%M')}", body_style))
            story.append(_rtl_paragraph("هذا التقرير يعرض السجل الموحد لجميع أعمال الصيانة المكتملة والحالية والمجدولة.", italic_style))
            story.append(Spacer(1, 10))

            vehicle_info_rows = [
                [
                    _rtl_paragraph("رقم اللوحة", table_label_style),
                    _rtl_paragraph(selected_car.plate_number, table_value_style),
                    _rtl_paragraph("السيارة", table_label_style),
                    _rtl_paragraph(f"{selected_car.brand} {selected_car.get_vehicle_type_display() or selected_car.vehicle_type}", table_value_style),
                ],
                [
                    _rtl_paragraph("الموديل / السنة", table_label_style),
                    _rtl_paragraph(str(selected_car.year or "-"), table_value_style),
                    _rtl_paragraph("المنطقة", table_label_style),
                    _rtl_paragraph(selected_car.region or "-", table_value_style),
                ],
                [
                    _rtl_paragraph("القسم", table_label_style),
                    _rtl_paragraph(selected_car.department or "-", table_value_style),
                    _rtl_paragraph("العداد الحالي", table_label_style),
                    _rtl_paragraph(f"{int(selected_car.current_mileage or 0):,}", table_value_style),
                ],
            ]
            vehicle_info = Table(
                _rtl_table_matrix(vehicle_info_rows),
                colWidths=_rtl_col_widths([60, 170, 80, 190]),
            )
            vehicle_info.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.whitesmoke),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1d5db")),
                        ("FONTNAME", (0, 0), (-1, -1), font_family["regular"]),
                        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                    ]
                )
            )
            story.append(vehicle_info)
            story.append(Spacer(1, 12))

            story.append(_rtl_paragraph("الملخص الإحصائي للصيانة", heading_style))
            kpi_table_rows = [
                [_rtl_paragraph("إجمالي الطلبات", table_label_style), _rtl_paragraph(str(report_data["maintenance_count"]), table_value_style), _rtl_paragraph("نسبة الإنجاز", table_label_style), _rtl_paragraph(f"{summary['completion_rate']}%", table_value_style)],
                [_rtl_paragraph("مكتملة", table_label_style), _rtl_paragraph(str(summary["completed_count"]), table_value_style), _rtl_paragraph("قيد التنفيذ", table_label_style), _rtl_paragraph(str(summary["in_progress_count"]), table_value_style)],
                [_rtl_paragraph("مجدولة", table_label_style), _rtl_paragraph(str(summary["scheduled_count"]), table_value_style), _rtl_paragraph("إجمالي الصور", table_label_style), _rtl_paragraph(str(summary["total_images"]), table_value_style)],
                [_rtl_paragraph("قيود التكاليف", table_label_style), _rtl_paragraph(str(summary["total_cost_entries"]), table_value_style), _rtl_paragraph("إجمالي التكلفة", table_label_style), _rtl_paragraph(f"{summary['total_cost_amount']:.2f}", table_value_style)],
            ]
            kpi_table = Table(
                _rtl_table_matrix(kpi_table_rows),
                colWidths=_rtl_col_widths([90, 120, 100, 190]),
            )
            kpi_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f9fafb")),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1d5db")),
                        ("FONTNAME", (0, 0), (-1, -1), font_family["regular"]),
                        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                    ]
                )
            )
            story.append(kpi_table)
            story.append(Spacer(1, 12))

            story.append(_rtl_paragraph("السجل الموحد لجميع عمليات الصيانة", heading_style))
            log_data = [[
                _rtl_paragraph("الرقم", table_header_style),
                _rtl_paragraph("وصف المشكلة", table_header_style),
                _rtl_paragraph("الحالة", table_header_style),
                _rtl_paragraph("أنشئ في", table_header_style),
                _rtl_paragraph("اكتمل في", table_header_style),
                _rtl_paragraph("الأيام", table_header_style),
                _rtl_paragraph("التكلفة", table_header_style),
                _rtl_paragraph("ملاحظة بعد اكتمال الصيانة", table_header_style),
            ]]
            for row in rows:
                req = row["request"]
                problem_description = req.description or "-"
                completion_note = req.completion_comment or "-"
                created_date = timezone.localtime(req.created_at).strftime("%Y/%m/%d") if req.created_at else "-"
                completed_at = req.get_effective_completed_at()
                completed_date = timezone.localtime(completed_at).strftime("%Y/%m/%d") if completed_at else "-"
                log_data.append(
                    [
                        _rtl_paragraph(f"#{req.pk}", table_value_style),
                        _rtl_paragraph(problem_description, note_style, max_width=98),
                        _rtl_paragraph(row["state_label"], table_value_style),
                        _rtl_paragraph(created_date, table_value_style),
                        _rtl_paragraph(completed_date, table_value_style),
                        _rtl_paragraph(str(row["days_in_maintenance"]), table_value_style),
                        _rtl_paragraph(f"{row['cost_amount']:.2f}", table_value_style),
                        _rtl_paragraph(completion_note, note_style, max_width=122),
                    ]
                )
            log_table = Table(
                _rtl_table_matrix(log_data),
                colWidths=_rtl_col_widths([34, 110, 56, 66, 66, 34, 50, 134]),
                repeatRows=1,
            )
            log_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dbeafe")),
                        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                        ("FONTNAME", (0, 0), (-1, -1), font_family["regular"]),
                        ("FONTSIZE", (0, 0), (-1, -1), 7.2),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                    ]
                )
            )
            story.append(log_table)

            def draw_page_header_footer(pdf_canvas, _doc):
                pdf_canvas.saveState()
                pdf_canvas.setFont(font_family["regular"], 8)
                pdf_canvas.setFillColor(colors.HexColor("#6b7280"))
                pdf_canvas.drawRightString(A4[0] - 28, A4[1] - 18, _canvas_rtl_text(f"CarFlow | السيارة: {selected_car.plate_number}"))
                pdf_canvas.drawRightString(A4[0] - 28, 18, _canvas_rtl_text(f"الصفحة {_doc.page}"))
                pdf_canvas.restoreState()

            doc.build(story, onFirstPage=draw_page_header_footer, onLaterPages=draw_page_header_footer)
            response.write(buffer.getvalue())
            return response
        except ArabicPdfFontConfigurationError as exc:
            logger.exception("Arabic PDF generation aborted due to font configuration issue", extra={"car_id": selected_car.pk})
            return HttpResponse(
                f"تعذر إنشاء ملف PDF بالعربية لأن الخطوط العربية غير مهيأة على الخادم.\n{exc}",
                content_type="text/plain; charset=utf-8",
                status=500,
            )
        except Exception:
            logger.exception("Unexpected error while generating Arabic car maintenance PDF", extra={"car_id": selected_car.pk})
            return HttpResponse(
                "حدث خطأ غير متوقع أثناء إنشاء ملف PDF العربي. تم تسجيل الخطأ للمراجعة.",
                content_type="text/plain; charset=utf-8",
                status=500,
            )
