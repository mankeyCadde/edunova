"""Course administration API (Phase 11), mounted at /api/v1/admin/."""
from django.urls import path

from . import views_admin as v

urlpatterns = [
    path("courses/queue/", v.QueueView.as_view(), name="admin-course-queue"),
    path("courses/queue/summary/", v.QueueSummaryView.as_view(), name="admin-course-queue-summary"),
    path("courses/<int:pk>/review/", v.ReviewView.as_view(), name="admin-course-review"),
    path("revisions/<int:pk>/<str:decision>/", v.RevisionDecisionView.as_view(), name="admin-revision-decision"),
    path("categories/", v.CategoryListView.as_view(), name="admin-categories"),
    path("categories/<slug:slug>/", v.CategoryDetailView.as_view(), name="admin-category"),
]
