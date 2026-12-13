from django.urls import path

from . import views

urlpatterns = [
    path("dashboard/", views.AdminDashboardView.as_view(), name="admin-dashboard"),
    path("health/", views.AdminHealthView.as_view(), name="admin-health"),
    path("reports/", views.AdminReportsView.as_view(), name="admin-reports"),
    path("reports/export.csv", views.AdminReportsCsvView.as_view(), name="admin-reports-csv"),
]
