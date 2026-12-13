"""Phase 12 public endpoints, mounted at /api/v1/: course reviews and certificate verification."""
from django.urls import path

from . import views_progress as v

urlpatterns = [
    path("courses/<int:pk>/reviews/", v.CourseReviewListView.as_view(), name="course-reviews"),
    path("courses/<int:pk>/reviews/mine/", v.MyReviewView.as_view(), name="course-review-mine"),
    path("certificates/verify/<str:code>/", v.CertificateVerifyView.as_view(), name="certificate-verify"),
]
