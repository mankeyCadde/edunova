from django.apps import AppConfig


class AssignmentsConfig(AppConfig):
    name = "apps.assignments"
    label = "assignments"
    verbose_name = "Assignments"

    def ready(self):
        from . import signals  # noqa: F401  (file cleanup, course duplication, lesson completion rule)
