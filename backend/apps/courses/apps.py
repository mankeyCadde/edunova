from django.apps import AppConfig


class CoursesConfig(AppConfig):
    name = "apps.courses"
    label = "courses"
    verbose_name = "Courses"

    def ready(self):
        from . import signals  # noqa: F401  (keep cached course counters current)
