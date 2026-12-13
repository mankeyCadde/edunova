"""Student quiz API, mounted at /api/v1/learn/ next to the learning app (Phase 8). See views.py."""
from django.urls import path

from . import views

urlpatterns = [
    path("quizzes/", views.MyQuizListView.as_view(), name="learn-quizzes"),
    path("courses/<int:pk>/quizzes/", views.CourseQuizListView.as_view(), name="learn-course-quizzes"),
    path("quizzes/<int:pk>/", views.QuizDetailView.as_view(), name="learn-quiz"),
    path("quizzes/<int:pk>/attempts/", views.StartAttemptView.as_view(), name="learn-quiz-start"),
    path("attempts/<int:pk>/", views.AttemptView.as_view(), name="learn-attempt"),
    path("attempts/<int:pk>/submit/", views.SubmitAttemptView.as_view(), name="learn-attempt-submit"),
]
