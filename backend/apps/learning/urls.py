"""Learning API, mounted at /api/v1/learn/ (Phase 7)."""
from django.urls import path

from . import views, views_progress

urlpatterns = [
    path("enrollments/", views.EnrollmentListView.as_view(), name="learn-enrollments"),
    path("courses/<int:pk>/", views.LearnCourseView.as_view(), name="learn-course"),
    path("courses/<int:pk>/enroll/", views.EnrollView.as_view(), name="learn-enroll"),
    path("lessons/<int:pk>/", views.LessonView.as_view(), name="learn-lesson"),
    path("lessons/<int:pk>/complete/", views.LessonCompleteView.as_view(), name="learn-lesson-complete"),
    path("lessons/<int:pk>/progress/", views.LessonProgressView.as_view(), name="learn-lesson-progress"),
    path("lessons/<int:pk>/notes/", views.LessonNotesView.as_view(), name="learn-lesson-notes"),
    path("notes/<int:pk>/", views.NoteDetailView.as_view(), name="learn-note"),
    path("bookmarks/courses/", views.CourseBookmarkListView.as_view(), name="learn-course-bookmarks"),
    path("bookmarks/courses/<int:pk>/", views.CourseBookmarkView.as_view(), name="learn-course-bookmark"),
    path("bookmarks/lessons/", views.LessonBookmarkListView.as_view(), name="learn-lesson-bookmarks"),
    path("bookmarks/lessons/<int:pk>/", views.LessonBookmarkView.as_view(), name="learn-lesson-bookmark"),
    path("resources/<int:pk>/download/", views.ResourceDownloadView.as_view(), name="learn-resource-download"),
    # Phase 12
    path("progress/", views_progress.ProgressView.as_view(), name="learn-progress"),
    path("certificates/", views_progress.MyCertificatesView.as_view(), name="learn-certificates"),
]
