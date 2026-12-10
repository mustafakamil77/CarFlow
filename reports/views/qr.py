import logging
from django.utils import timezone
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.views.generic import TemplateView
from project.http import get_client_ip
from project.media import serve_media_file
from project.ratelimit import is_rate_limited
from fleet.models import Branch, Car, CarDocument
from pending_requests.models import PendingMileageReport
logger = logging.getLogger(__name__)
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.utils.decorators import method_decorator
from django.views import View
from pending_requests.models import PendingMaintenanceImage, PendingMaintenanceReport


class VehicleQRSuccessView(TemplateView):
    template_name = "reports/qr_success.html"


@method_decorator(ensure_csrf_cookie, name='dispatch')
class VehicleQRReportView(TemplateView):
    template_name = "reports/qr_vehicle_report_form.html"

    def dispatch(self, request, *args, **kwargs):
        token = (kwargs.get("token") or "").strip()
        if len(token) < 32:
            return render(request, "reports/qr_invalid.html", status=404)

        vehicle = Car.objects.filter(qr_token=token, qr_enabled=True).first()
        if not vehicle:
            return render(request, "reports/qr_invalid.html", status=404)

        self.vehicle = vehicle
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["vehicle"] = self.vehicle
        context["vehicle_types"] = Car.VEHICLE_TYPES if hasattr(Car, 'VEHICLE_TYPES') else [
            ('sedan', 'Sedan'), ('suv', 'SUV'), ('truck', 'Truck'), ('van', 'Van'), ('bus', 'Bus')
        ]

        doc_type_labels_ar = {
            "license": "رخصة القيادة",
            "transport_license": "رخصة النقل",
            "insurance": "التأمين",
            "inspection": "الفحص الدوري",
        }
        doc_type_labels_en = {
            "license": "License",
            "transport_license": "Transport License",
            "insurance": "Insurance",
            "inspection": "Inspection",
        }

        today = timezone.localdate()
        documents = []
        for doc in self.vehicle.documents.all().order_by("-expiry_date"):
            if doc.expiry_date:
                days_left = (doc.expiry_date - today).days
                if days_left < 0:
                    status_key = "expired"
                    status_label_ar = "منتهي"
                    status_label_en = "Expired"
                elif days_left <= 30:
                    status_key = "expiring_soon"
                    status_label_ar = f"ينتهي خلال {days_left} يوم"
                    status_label_en = f"Expires in {days_left} days"
                else:
                    status_key = "valid"
                    status_label_ar = "ساري"
                    status_label_en = "Valid"
            else:
                days_left = None
                status_key = "unknown"
                status_label_ar = "غير محدد"
                status_label_en = "Not specified"

            documents.append({
                "id": doc.id,
                "document_type": doc.document_type,
                "document_type_label_ar": doc_type_labels_ar.get(doc.document_type, doc.document_type),
                "document_type_label_en": doc_type_labels_en.get(doc.document_type, doc.document_type),
                "number": doc.number,
                "issue_date": doc.issue_date.strftime("%Y/%m/%d") if doc.issue_date else "-",
                "expiry_date": doc.expiry_date.strftime("%Y/%m/%d") if doc.expiry_date else "-",
                "image_url": (
                    reverse("qr_document_image", kwargs={"token": self.vehicle.qr_token, "doc_id": doc.id})
                    if doc.image
                    else ""
                ),
                "status_key": status_key,
                "status_label_ar": status_label_ar,
                "status_label_en": status_label_en,
                "days_left": days_left,
            })

        context["documents"] = documents
        return context


@method_decorator(ensure_csrf_cookie, name="dispatch")
class BranchQRReportView(TemplateView):
    template_name = "reports/qr_branch_report_form.html"

    def dispatch(self, request, *args, **kwargs):
        token = (kwargs.get("token") or "").strip()
        if len(token) < 32:
            return render(request, "reports/qr_invalid.html", status=404)

        branch = Branch.objects.filter(qr_token=token, qr_enabled=True, is_active=True).first()
        if not branch:
            return render(request, "reports/qr_invalid.html", status=404)

        self.branch = branch
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["branch"] = self.branch
        return context


QR_GENERIC_ERROR = "تعذر إرسال الطلب، حاول مرة أخرى / Could not submit the request, please try again."


QR_RATE_LIMIT_ERROR = "عدد الطلبات كبير، حاول بعد قليل / Too many requests, please try again later."


def _qr_rate_limited(request, scope, token):
    ip = get_client_ip(request) or "unknown"
    ip_limit, ip_window = getattr(settings, "QR_RATELIMIT_PER_IP", (10, 600))
    token_limit, token_window = getattr(settings, "QR_RATELIMIT_PER_TOKEN", (30, 3600))
    return is_rate_limited(f"qr:ip:{ip}", ip_limit, ip_window) or is_rate_limited(
        f"qr:{scope}:{token}", token_limit, token_window
    )


def _qr_rate_limit_response():
    return JsonResponse({"error": QR_RATE_LIMIT_ERROR}, status=429)


def _qr_error_response(exc):
    """Validation problems (e.g. a bad image) are shown to the submitter;
    anything else is logged and hidden behind a generic message."""
    if isinstance(exc, ValidationError):
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)
    logger.exception("qr_submission_failed")
    return JsonResponse({"error": QR_GENERIC_ERROR}, status=500)


def _max_upload_bytes():
    return int((getattr(settings, "CARFLOW_IMAGE_OPTIMIZATION", {}) or {}).get("max_upload_bytes", 5 * 1024 * 1024))


def _validate_qr_images(images):
    """Return an error JsonResponse, or None when the images are acceptable."""
    if len(images) < 1 or len(images) > 10:
        return JsonResponse({"error": "Please upload between 1 and 10 images"}, status=400)
    max_bytes = _max_upload_bytes()
    total_size = 0
    for img in images:
        size = int(getattr(img, "size", 0) or 0)
        total_size += size
        if size > max_bytes:
            return JsonResponse({"error": f"Each image must be <= {max_bytes // (1024 * 1024)}MB"}, status=400)
    if total_size > (max_bytes * 10):
        return JsonResponse({"error": "Total images size is too large"}, status=400)
    return None


def _submitter_fields(request):
    return {
        "submitter_name": (request.POST.get("submitter_name") or "").strip(),
        "submitter_contact": (request.POST.get("submitter_contact") or "").strip(),
        "submitter_address": (request.POST.get("submitter_address") or "").strip(),
        "raw_data": {
            "ip": get_client_ip(request),
            "ua": request.META.get("HTTP_USER_AGENT", ""),
        },
    }


class QRDocumentImageView(View):
    """Public access to a car document image, only through that car's QR token."""

    def get(self, request, token, doc_id):
        document = (
            CarDocument.objects.select_related("car")
            .filter(pk=doc_id, car__qr_token=token, car__qr_enabled=True)
            .first()
        )
        if not document or not document.image:
            raise Http404
        return serve_media_file(request, document.image.name)


class QRSubmitMileageView(View):
    def post(self, request, token):
        vehicle = Car.objects.filter(qr_token=token, qr_enabled=True).first()
        if not vehicle:
            return JsonResponse({'error': 'Invalid token'}, status=404)
        if _qr_rate_limited(request, "car", token):
            return _qr_rate_limit_response()

        try:
            mileage = int(request.POST.get('mileage', 0))
        except (TypeError, ValueError):
            mileage = 0
        if mileage <= 0:
            return JsonResponse({'error': 'Mileage must be a positive number'}, status=400)

        image = request.FILES.get("odometerImage")
        if not image:
            return JsonResponse({'error': 'Odometer image is required'}, status=400)
        max_bytes = _max_upload_bytes()
        if int(getattr(image, "size", 0) or 0) > max_bytes:
            return JsonResponse({'error': f'Odometer image must be <= {max_bytes // (1024 * 1024)}MB'}, status=400)

        try:
            with transaction.atomic():
                pending = PendingMileageReport.objects.create(
                    car=vehicle,
                    mileage=mileage,
                    image=image,
                    **_submitter_fields(request),
                )
        except Exception as exc:
            return _qr_error_response(exc)

        return JsonResponse(
            {
                'success': True,
                'request_id': pending.id,
                # Uploaded files need a login now; the form shows its local preview.
                'image_url': '',
                'received_at': timezone.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        )


class QRSubmitMaintenanceView(View):
    def post(self, request, token):
        vehicle = Car.objects.filter(qr_token=token, qr_enabled=True).first()
        if not vehicle:
            return JsonResponse({'error': 'Invalid token'}, status=404)
        if _qr_rate_limited(request, "car", token):
            return _qr_rate_limit_response()

        description = request.POST.get('description', '').strip()
        if len(description) < 4 or len(description) > 1000:
            return JsonResponse({'error': 'Description must be between 4 and 1000 characters'}, status=400)

        images = request.FILES.getlist('images')
        error = _validate_qr_images(images)
        if error:
            return error

        try:
            with transaction.atomic():
                pending = PendingMaintenanceReport.objects.create(
                    car=vehicle,
                    title="",
                    description=description,
                    status="pending",
                    **_submitter_fields(request),
                )
                pending.title = f"طلب صيانة {pending.id}"
                pending.save(update_fields=["title"])
                for img in images:
                    PendingMaintenanceImage.objects.create(report=pending, image=img)
        except Exception as exc:
            return _qr_error_response(exc)

        return JsonResponse({
            'success': True,
            'request_id': pending.id,
            'received_at': timezone.now().strftime("%Y-%m-%d %H:%M:%S")
        })


class QRSubmitBranchMaintenanceView(View):
    def post(self, request, token):
        branch = Branch.objects.filter(qr_token=token, qr_enabled=True, is_active=True).first()
        if not branch:
            return JsonResponse({"error": "Invalid token"}, status=404)
        if _qr_rate_limited(request, "branch", token):
            return _qr_rate_limit_response()

        description = request.POST.get("description", "").strip()
        if len(description) < 4 or len(description) > 1000:
            return JsonResponse({"error": "Description must be between 4 and 1000 characters"}, status=400)

        images = request.FILES.getlist("images")
        error = _validate_qr_images(images)
        if error:
            return error

        try:
            with transaction.atomic():
                pending = PendingMaintenanceReport.objects.create(
                    car=None,
                    branch=branch,
                    title="",
                    description=description,
                    status="pending",
                    **_submitter_fields(request),
                )
                pending.title = f"طلب صيانة فرع {pending.id}"
                pending.save(update_fields=["title"])
                for img in images:
                    PendingMaintenanceImage.objects.create(report=pending, image=img)
        except Exception as exc:
            return _qr_error_response(exc)

        return JsonResponse(
            {
                "success": True,
                "request_id": pending.id,
                "received_at": timezone.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
