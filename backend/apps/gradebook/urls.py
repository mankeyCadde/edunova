from django.urls import path

from .views import GradebookView

urlpatterns = [
    path("gradebook/", GradebookView.as_view(), name="gradebook"),
]
