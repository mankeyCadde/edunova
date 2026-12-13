from django.urls import path

from . import views

urlpatterns = [
    path("announcements/", views.ManageAnnouncementListView.as_view(), name="manage-announcements"),
    path("announcements/courses/", views.ManageAnnouncementCoursesView.as_view(), name="manage-announcement-courses"),
    path("announcements/<int:pk>/", views.ManageAnnouncementDetailView.as_view(), name="manage-announcement"),
]
