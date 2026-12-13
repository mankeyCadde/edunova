"""Public catalog API, mounted at /api/v1/."""
from django.urls import path

from . import views

urlpatterns = [
    path("categories/", views.CategoryListView.as_view(), name="categories"),
    path("courses/", views.CourseListView.as_view(), name="courses"),
    path("courses/<int:pk>/", views.CourseDetailView.as_view(), name="course-detail"),
    path("courses/<int:pk>/related/", views.CourseRelatedView.as_view(), name="course-related"),
    path("instructors/", views.InstructorListView.as_view(), name="instructors"),
    path("testimonials/", views.TestimonialListView.as_view(), name="testimonials"),
    path("stats/public/", views.PublicStatsView.as_view(), name="public-stats"),
]
