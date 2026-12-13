from django.urls import path

from . import views

urlpatterns = [
    path("courses/<int:pk>/assignments/", views.ManageCourseAssignmentsView.as_view(), name="manage-course-assignments"),
    path("assignments/<int:pk>/", views.ManageAssignmentView.as_view(), name="manage-assignment"),
    path("assignments/<int:pk>/attachments/", views.ManageAttachmentsView.as_view(), name="manage-assignment-attachments"),
    path("assignment-attachments/<int:pk>/", views.ManageAttachmentView.as_view(), name="manage-attachment"),
    path("assignment-attachments/<int:pk>/download/", views.ManageAttachmentDownloadView.as_view(),
         name="manage-attachment-download"),
    path("submissions/", views.ManageSubmissionListView.as_view(), name="manage-submissions"),
    path("submissions/summary/", views.ManageSubmissionSummaryView.as_view(), name="manage-submission-summary"),
    path("submissions/<int:pk>/", views.ManageSubmissionView.as_view(), name="manage-submission"),
    path("submissions/<int:pk>/grade/", views.GradeView.as_view(), name="manage-submission-grade"),
    path("submissions/<int:pk>/request-resubmission/", views.RequestResubmissionView.as_view(),
         name="manage-submission-resubmission"),
    path("submission-files/<int:pk>/download/", views.ManageFileDownloadView.as_view(), name="manage-submission-file-download"),
]
