"""Report views, split by area. Names are re-exported so imports such as
``from reports.views import DashboardView`` keep working."""

from .dashboard import (  # noqa: F401
    DashboardAnalyticsApiView,
    DashboardView,
    MileageMonthlyReportView,
)
from .exports import KPIPdfView, VehiclesExportView, VehiclesQRPdfView  # noqa: F401
from .maintenance_report import CarMaintenanceReportPdfView, CarMaintenanceReportView  # noqa: F401
from .pdf_utils import (  # noqa: F401
    ArabicPdfFontConfigurationError,
    _canvas_rtl_text,
    _get_pdf_font_family,
    _rtl_col_widths,
    _rtl_table_matrix,
    _rtl_text,
    _wrap_rtl_text_lines,
    ar,
)
from .qr import (  # noqa: F401
    BranchQRReportView,
    QRDocumentImageView,
    QRSubmitBranchMaintenanceView,
    QRSubmitMaintenanceView,
    QRSubmitMileageView,
    VehicleQRReportView,
    VehicleQRSuccessView,
)
