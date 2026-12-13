from django.urls import path
from .views import (
    BranchMaintenanceRequestListView,
    MaintenanceRequestListView,
    MaintenanceRequestDetailView,
    MaintenanceRequestReportView,
    MaintenanceRequestCreateView,
    MaintenanceRequestCreateForCarView,
    MaintenanceImageUploadView,
    MaintenanceRequestUpdateView,
    MaintenanceRequestDeleteView,
    MaintenanceRequestCompleteView,
    MaintenanceRequestReopenView,
    MaintenanceRequestApproveView,
    MaintenanceRequestRejectView,
    MaintenanceRequestCompletionDeleteView,
    MaintenanceImageDeleteView,
)
from .views_mobile import (
    BranchMaintenanceMobileView,
    CentralMaintenanceMobileView,
    MaintenanceActionAPI,
    MaintenanceRequestDetailAPI,
    MaintenanceRequestsFeedAPI,
    PendingMaintenanceActionAPI,
)

app_name = "maintenance"

urlpatterns = [
    path("requests/", MaintenanceRequestListView.as_view(), name="request_list"),
    path("branch-requests/", BranchMaintenanceRequestListView.as_view(), name="branch_request_list"),
    path("requests/new/", MaintenanceRequestCreateView.as_view(), name="request_create"),
    path("requests/new/<int:car_pk>/", MaintenanceRequestCreateForCarView.as_view(), name="request_create_for_car"),
    path("requests/<int:pk>/", MaintenanceRequestDetailView.as_view(), name="request_detail"),
    path("requests/<int:pk>/report/", MaintenanceRequestReportView.as_view(), name="request_report"),
    path("requests/<int:pk>/edit/", MaintenanceRequestUpdateView.as_view(), name="request_edit"),
    path("requests/<int:pk>/delete/", MaintenanceRequestDeleteView.as_view(), name="request_delete"),
    path("requests/<int:pk>/approve/", MaintenanceRequestApproveView.as_view(), name="request_approve"),
    path("requests/<int:pk>/reject/", MaintenanceRequestRejectView.as_view(), name="request_reject"),
    path("requests/<int:pk>/complete/", MaintenanceRequestCompleteView.as_view(), name="request_complete"),
    path("requests/<int:pk>/reopen/", MaintenanceRequestReopenView.as_view(), name="request_reopen"),
    path("requests/<int:pk>/completion/delete/", MaintenanceRequestCompletionDeleteView.as_view(), name="request_completion_delete"),
    path("requests/<int:pk>/images/upload/", MaintenanceImageUploadView.as_view(), name="image_upload"),
    path("images/<int:pk>/delete/", MaintenanceImageDeleteView.as_view(), name="image_delete"),

    path("mobile/central/", CentralMaintenanceMobileView.as_view(), name="mobile_central"),
    path("mobile/branch/", BranchMaintenanceMobileView.as_view(), name="mobile_branch"),
    path("api/mobile/maintenance/feed/", MaintenanceRequestsFeedAPI.as_view(), name="mobile_feed"),
    path("api/mobile/maintenance/requests/<int:pk>/", MaintenanceRequestDetailAPI.as_view(), name="mobile_detail"),
    path("api/mobile/maintenance/requests/<int:pk>/<slug:action>/", MaintenanceActionAPI.as_view(), name="mobile_action"),
    path("api/mobile/maintenance/pending/<int:pk>/<slug:action>/", PendingMaintenanceActionAPI.as_view(), name="mobile_pending_action"),
]
