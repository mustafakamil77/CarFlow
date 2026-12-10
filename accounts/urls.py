from django.urls import path
from django.views.generic import TemplateView
from .views import (
    DashboardView,
    UserProfileView,
    UserProfileUpdateAPI,
    UserProfilePhotoAPI,
)

app_name = "accounts"

urlpatterns = [
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("settings/", TemplateView.as_view(template_name="accounts/settings.html"), name="settings"),
    path("profile/", UserProfileView.as_view(), name="profile"),
    path("profile/api/update/", UserProfileUpdateAPI.as_view(), name="profile_update_api"),
    path("profile/api/photo/", UserProfilePhotoAPI.as_view(), name="profile_photo_api"),
]
