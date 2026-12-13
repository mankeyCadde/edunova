from django.urls import path

from . import views

urlpatterns = [
    path("dashboard/", views.InstructorDashboardView.as_view(), name="instructor-dashboard"),
    path("students/", views.InstructorStudentsView.as_view(), name="instructor-students"),
    path("students/export.csv", views.InstructorStudentsCsvView.as_view(), name="instructor-students-csv"),
    path("students/<int:pk>/", views.InstructorStudentDetailView.as_view(), name="instructor-student"),
    path("analytics/", views.InstructorAnalyticsView.as_view(), name="instructor-analytics"),
]
