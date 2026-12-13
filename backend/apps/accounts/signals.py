"""Auto-create related account rows."""
from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import InstructorProfile, UserPreferences


@receiver(post_save, sender=settings.AUTH_USER_MODEL, dispatch_uid="accounts.create_related_rows")
def create_related_rows(sender, instance, created, raw=False, **kwargs):
    if raw:  # loaddata: fixtures provide their own rows
        return
    if created:
        UserPreferences.objects.get_or_create(user=instance)
    if instance.role == instance.Role.INSTRUCTOR:
        # Also covers a student being promoted to instructor later on.
        InstructorProfile.objects.get_or_create(user=instance)
