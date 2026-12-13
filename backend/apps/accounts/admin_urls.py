"""User administration API (Phase 11), mounted at /api/v1/admin/ (next to core's settings and audit log)."""
from django.urls import path

from . import views_admin as v

urlpatterns = [
    path("users/", v.UserListView.as_view(), name="admin-users"),
    path("users/summary/", v.UserSummaryView.as_view(), name="admin-users-summary"),
    path("users/<int:pk>/", v.UserDetailView.as_view(), name="admin-user"),
    path("users/<int:pk>/send-reset/", v.UserSendResetView.as_view(), name="admin-user-send-reset"),
    path("instructor-applications/", v.ApplicationListView.as_view(), name="admin-applications"),
    path("instructor-applications/<int:pk>/<str:decision>/", v.ApplicationDecisionView.as_view(),
         name="admin-application-decision"),
]
