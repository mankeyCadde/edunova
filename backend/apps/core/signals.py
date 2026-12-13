from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import PlatformSettings
from .services import clear_platform_settings_cache


@receiver(post_save, sender=PlatformSettings, dispatch_uid="core.clear_platform_settings_cache")
def platform_settings_saved(sender, **kwargs):
    clear_platform_settings_cache()
