from django.urls import path

from . import views

urlpatterns = [
    path("announcements/", views.StudentAnnouncementListView.as_view(), name="learn-announcements"),
    path("announcements/<int:pk>/", views.StudentAnnouncementDetailView.as_view(), name="learn-announcement"),
]
