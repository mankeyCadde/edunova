"""Routes for /api/v1/ (notifications, messages, Q&A). See views.py for the full list."""
from django.urls import path

from . import views

urlpatterns = [
    path("notifications/", views.NotificationListView.as_view(), name="notifications"),
    path("notifications/summary/", views.NotificationSummaryView.as_view(), name="notifications-summary"),
    path("notifications/read-all/", views.NotificationReadAllView.as_view(), name="notifications-read-all"),
    path("notifications/<int:pk>/read/", views.NotificationReadView.as_view(), name="notification-read"),
    path("messages/", views.MessageListView.as_view(), name="messages"),
    path("messages/recipients/", views.RecipientsView.as_view(), name="message-recipients"),
    path("messages/with/<int:pk>/", views.ConversationView.as_view(), name="conversation"),
    path("qa/lessons/<int:pk>/threads/", views.LessonThreadsView.as_view(), name="qa-lesson-threads"),
    path("qa/threads/<int:pk>/", views.ThreadView.as_view(), name="qa-thread"),
    path("qa/threads/<int:pk>/replies/", views.ThreadRepliesView.as_view(), name="qa-thread-replies"),
    path("qa/threads/<int:pk>/like/", views.ThreadLikeView.as_view(), name="qa-thread-like"),
    path("qa/replies/<int:pk>/", views.ReplyView.as_view(), name="qa-reply"),
    path("qa/questions/", views.ManagedQuestionsView.as_view(), name="qa-questions"),
    path("qa/questions/summary/", views.ManagedQuestionsSummaryView.as_view(), name="qa-questions-summary"),
]
