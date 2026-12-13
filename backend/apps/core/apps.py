from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "apps.core"
    label = "core"
    verbose_name = "Core"

    def ready(self):
        from . import checks, schema, signals  # noqa: F401  (deploy checks; OpenAPI extensions; settings cache invalidation)
