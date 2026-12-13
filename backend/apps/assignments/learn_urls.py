from django.urls import path

from . import views

urlpatterns = [
    path("assignments/", views.MyAssignmentListView.as_view(), name="learn-assignments"),
    path("assignments/summary/", views.MyAssignmentSummaryView.as_view(), name="learn-assignment-summary"),
    path("courses/<int:pk>/assignments/", views.CourseAssignmentListView.as_view(), name="learn-course-assignments"),
    path("assignments/<int:pk>/", views.AssignmentDetailView.as_view(), name="learn-assignment"),
    path("assignments/<int:pk>/draft/", views.DraftView.as_view(), name="learn-assignment-draft"),
    path("submissions/<int:pk>/files/", views.SubmissionFilesView.as_view(), name="learn-submission-files"),
    path("submissions/<int:pk>/submit/", views.SubmitView.as_view(), name="learn-submission-submit"),
    path("submissions/<int:pk>/withdraw/", views.WithdrawView.as_view(), name="learn-submission-withdraw"),
    path("submission-files/<int:pk>/", views.SubmissionFileView.as_view(), name="learn-submission-file"),
    path("submission-files/<int:pk>/download/", views.StudentFileDownloadView.as_view(), name="learn-submission-file-download"),
    path("assignment-attachments/<int:pk>/download/", views.StudentAttachmentDownloadView.as_view(),
         name="learn-attachment-download"),
]
