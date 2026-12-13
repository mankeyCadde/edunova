from django.urls import path

from . import views

urlpatterns = [
    path("dashboard/", views.StudentDashboardView.as_view(), name="learn-dashboard"),
    path("streak/", views.StreakView.as_view(), name="learn-streak"),
    path("recommended/", views.RecommendedView.as_view(), name="learn-recommended"),
]
