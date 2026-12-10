import logging
from io import BytesIO
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.generic import TemplateView
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from accounts.models import Region
from accounts.permissions import FleetManagerRequiredMixin
from fleet.models import Car
from fuel.models import FuelLog
logger = logging.getLogger(__name__)


class KPIPdfView(FleetManagerRequiredMixin, TemplateView):
    def get(self, request, *args, **kwargs):
        response = HttpResponse(content_type="application/pdf")
        response["Content-Disposition"] = "inline; filename=\"kpis.pdf\""
        p = canvas.Canvas(response, pagesize=A4)
        width, height = A4
        p.setFont("Helvetica-Bold", 16)
        p.drawString(50, height - 50, "Fuel KPIs by Car")
        data = (
            FuelLog.objects.values("car__plate_number")
            .annotate(total_liters=Sum("liters"), total_cost=Sum("price"))
            .order_by("car__plate_number")
        )
        y = height - 100
        p.setFont("Helvetica", 12)
        p.drawString(50, y, "Plate")
        p.drawString(200, y, "Total Liters")
        p.drawString(350, y, "Total Cost")
        y -= 20
        for d in data:
            p.drawString(50, y, str(d["car__plate_number"]))
            p.drawString(200, y, f"{float(d.get('total_liters') or 0):.2f}")
            p.drawString(350, y, f"{float(d['total_cost'] or 0):.2f}")
            y -= 20
            if y < 50:
                p.showPage()
                y = height - 50
        p.showPage()
        p.save()
        return response


class VehiclesQRPdfView(FleetManagerRequiredMixin, TemplateView):
    def get(self, request, *args, **kwargs):
        region_param = (request.GET.get("region") or "").strip()

        selected_region = None
        if region_param:
            if region_param.isdigit():
                selected_region = Region.objects.filter(pk=int(region_param)).first()
            if not selected_region:
                selected_region = Region.objects.filter(code=region_param).first()
            if not selected_region:
                selected_region = Region.objects.filter(name=region_param).first()

        if selected_region:
            regions = [selected_region]
        else:
            regions = list(Region.objects.all())

        def build_qr_image_reader(url):
            import qrcode

            qr = qrcode.QRCode(
                version=None,
                error_correction=qrcode.constants.ERROR_CORRECT_M,
                box_size=10,
                border=2,
            )
            qr.add_data(url)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buffer = BytesIO()
            img.save(buffer, format="PNG")
            buffer.seek(0)
            return ImageReader(buffer)

        response = HttpResponse(content_type="application/pdf")
        filename_suffix = selected_region.code if selected_region else "all_regions"
        response["Content-Disposition"] = f'inline; filename="vehicles_qr_{filename_suffix}.pdf"'

        p = canvas.Canvas(response, pagesize=A4, pageCompression=0)
        width, height = A4

        margin_x = 32
        margin_y = 32
        header_h = 56
        cols = 3
        rows = 4
        cell_w = (width - (2 * margin_x)) / cols
        grid_h = height - (2 * margin_y) - header_h
        cell_h = grid_h / rows

        def draw_header(title, page_num):
            p.setFont("Helvetica-Bold", 14)
            p.drawString(margin_x, height - margin_y - 18, title)
            p.setFont("Helvetica", 9)
            p.drawRightString(width - margin_x, height - margin_y - 16, f"Page {page_num}")

        def draw_cell_border(x, y, w, h):
            p.setLineWidth(0.4)
            p.setStrokeColorRGB(0.82, 0.84, 0.86)
            p.rect(x, y, w, h, stroke=1, fill=0)

        def draw_qr_item(car, idx):
            row = idx // cols
            col = idx % cols
            x0 = margin_x + (col * cell_w)
            y_top = height - margin_y - header_h
            y1 = y_top - (row * cell_h)
            y0 = y1 - cell_h

            draw_cell_border(x0, y0, cell_w, cell_h)

            car.ensure_qr_token()
            qr_url = car.get_qr_url() or request.build_absolute_uri(f"/r/{car.qr_token}/")
            img_reader = build_qr_image_reader(qr_url)

            label_id = f"V-{car.pk}"
            label_plate = car.plate_number

            label_space = 26
            pad = 10
            qr_size = min(cell_w - (2 * pad), cell_h - label_space - (2 * pad))
            qr_x = x0 + (cell_w - qr_size) / 2
            qr_y = y0 + label_space + pad

            p.drawImage(img_reader, qr_x, qr_y, width=qr_size, height=qr_size, preserveAspectRatio=True, mask="auto")

            p.setFont("Helvetica-Bold", 11)
            p.setFillColorRGB(0.05, 0.09, 0.16)
            p.drawCentredString(x0 + (cell_w / 2), y0 + 14, label_id)
            p.setFont("Helvetica", 9)
            p.setFillColorRGB(0.39, 0.43, 0.48)
            p.drawCentredString(x0 + (cell_w / 2), y0 + 3, label_plate)

        page_num = 1
        for region in regions:
            cars_qs = (
                Car.objects.filter(region=region, qr_enabled=True)
                .order_by("plate_number")
                .only("id", "plate_number", "qr_token", "qr_enabled")
            )
            cars = list(cars_qs)
            if not cars:
                continue

            title = f"Vehicle QR Codes - {region.code} - {region.name}"
            i = 0
            while i < len(cars):
                draw_header(title, page_num)
                batch = cars[i : i + (cols * rows)]
                for j, car in enumerate(batch):
                    draw_qr_item(car, j)
                i += cols * rows
                p.showPage()
                page_num += 1

        if page_num == 1:
            title = "Vehicle QR Codes"
            draw_header(title, page_num)
            p.setFont("Helvetica", 12)
            p.drawString(margin_x, height - margin_y - header_h - 24, "No vehicles found for the selected region.")
            p.showPage()

        p.save()
        return response


class VehiclesExportView(FleetManagerRequiredMixin, TemplateView):
    def get(self, request, *args, **kwargs):
        export_format = (request.GET.get("format") or "pdf").strip().lower()
        region_param = (request.GET.get("region") or "").strip()

        if export_format == "pdf":
            pdf_url = reverse("reports:vehicles_qr_pdf")
            if region_param:
                return redirect(f"{pdf_url}?region={region_param}")
            return redirect(pdf_url)

        selected_region = None
        if region_param:
            if region_param.isdigit():
                selected_region = Region.objects.filter(pk=int(region_param)).first()
            if not selected_region:
                selected_region = Region.objects.filter(code=region_param).first()
            if not selected_region:
                selected_region = Region.objects.filter(name=region_param).first()

        cars_qs = Car.objects.filter(qr_enabled=True).order_by("plate_number")
        if selected_region:
            cars_qs = cars_qs.filter(region=selected_region)
        cars_qs = cars_qs.select_related("region").only(
            "id",
            "plate_number",
            "qr_token",
            "qr_enabled",
            "region__code",
            "region__name",
        )

        rows = []
        for car in cars_qs:
            if not car.qr_token:
                car.ensure_qr_token()
                if car.qr_token:
                    Car.objects.filter(pk=car.pk).update(qr_token=car.qr_token)
            qr_url = car.get_qr_url() or (request.build_absolute_uri(f"/r/{car.qr_token}/") if car.qr_token else "")
            rows.append(
                {
                    "vehicle_id": f"V-{car.pk}",
                    "plate_number": car.plate_number,
                    "region_code": car.region.code if car.region else "",
                    "region_name": car.region.name if car.region else "",
                    "qr_url": qr_url,
                }
            )

        if export_format == "csv":
            import csv

            response = HttpResponse(content_type="text/csv; charset=utf-8")
            suffix = selected_region.code if selected_region else "all"
            response["Content-Disposition"] = f'attachment; filename="vehicles_qr_{suffix}.csv"'
            response.write("\ufeff")
            writer = csv.writer(response)
            writer.writerow(["Vehicle ID", "Plate Number", "Region Code", "Region Name", "QR URL"])
            for r in rows:
                writer.writerow([r["vehicle_id"], r["plate_number"], r["region_code"], r["region_name"], r["qr_url"]])
            return response

        if export_format in {"xlsx", "excel"}:
            from openpyxl import Workbook

            wb = Workbook()
            ws = wb.active
            ws.title = "Vehicles"
            ws.append(["Vehicle ID", "Plate Number", "Region Code", "Region Name", "QR URL"])
            for r in rows:
                ws.append([r["vehicle_id"], r["plate_number"], r["region_code"], r["region_name"], r["qr_url"]])

            buffer = BytesIO()
            wb.save(buffer)
            buffer.seek(0)

            response = HttpResponse(
                buffer.getvalue(),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            suffix = selected_region.code if selected_region else "all"
            response["Content-Disposition"] = f'attachment; filename="vehicles_qr_{suffix}.xlsx"'
            return response

        return HttpResponse("Unsupported export format", status=400)
