"""Quiz authoring API, mounted at /api/v1/manage/ (Phase 8). Included BEFORE the course management
routes, whose catch-all `courses/<id>/<action>/` would otherwise answer `courses/<id>/quizzes/`."""
from django.urls import path

from . import views

urlpatterns = [
    path("courses/<int:pk>/quizzes/", views.ManageCourseQuizzesView.as_view(), name="manage-course-quizzes"),
    path("quizzes/<int:pk>/", views.ManageQuizView.as_view(), name="manage-quiz"),
]
