from django.apps import AppConfig


class CommunicationConfig(AppConfig):
    name = "apps.communication"
    label = "communication"
    verbose_name = "Communication"

    def ready(self):
        from . import receivers  # noqa: F401  (notifications for events of Phases 2–9, 11–12)
