"""Administrator API, mounted at /api/v1/admin/."""
from django.urls import path

from . import views_admin

urlpatterns = [
    path("settings/", views_admin.PlatformSettingsView.as_view(), name="admin-settings"),
    path("audit-log/", views_admin.AuditLogListView.as_view(), name="admin-audit-log"),
    path("settings/logo/", views_admin.LogoView.as_view(), name="admin-settings-logo"),
    path("settings/test-email/", views_admin.TestEmailView.as_view(), name="admin-settings-test-email"),
    path("maintenance/clear-cache/", views_admin.ClearCacheView.as_view(), name="admin-maintenance-clear-cache"),
    path("maintenance/backups/", views_admin.BackupView.as_view(), name="admin-maintenance-backups"),
]
