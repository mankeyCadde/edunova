"""Password validator whose minimum length is set in PlatformSettings (Phase 3).

The setting only accepts 8-32, so the effective minimum can never drop below 8 (secure default),
even though the admin page's number input allows 6 (U22).
"""
from django.contrib.auth.password_validation import MinimumLengthValidator

from apps.core.services import get_platform_settings

FLOOR = 8


class PlatformMinimumLengthValidator(MinimumLengthValidator):
    def __init__(self, min_length=FLOOR):
        super().__init__(min_length=min_length)

    def _current(self):
        return max(FLOOR, get_platform_settings().min_password_length)

    def validate(self, password, user=None):
        self.min_length = self._current()
        super().validate(password, user)

    def get_help_text(self):
        self.min_length = self._current()
        return super().get_help_text()
