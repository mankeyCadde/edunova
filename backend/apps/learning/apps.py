from django.apps import AppConfig


class LearningConfig(AppConfig):
    name = "apps.learning"
    label = "learning"
    verbose_name = "Learning"

    def ready(self):
        from . import signals  # noqa: F401  (progress follows curriculum changes)
