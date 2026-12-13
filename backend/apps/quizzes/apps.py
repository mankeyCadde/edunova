from django.apps import AppConfig


class QuizzesConfig(AppConfig):
    name = "apps.quizzes"
    label = "quizzes"
    verbose_name = "Quizzes"

    def ready(self):
        from . import signals  # noqa: F401  (course duplication copies quizzes; U56 completion rule)
