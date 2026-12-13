"""Manager for the email-based User model (no username)."""
from django.contrib.auth.base_user import BaseUserManager


class UserManager(BaseUserManager):
    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email):
        """Emails are stored fully lower-case and trimmed, so lookups are case-insensitive."""
        return (email or "").strip().lower()

    def get_by_natural_key(self, username):
        # Used by ModelBackend.authenticate(): "Student@Mail.so" finds "student@mail.so".
        return self.get(**{self.model.USERNAME_FIELD: self.normalize_email(username)})

    def _create_user(self, email, password, **extra_fields):
        email = self.normalize_email(email)
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=email, **extra_fields)
        user.set_password(password)  # password=None -> unusable password (e.g. invited users)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("role", self.model.Role.STUDENT)
        extra_fields.setdefault("status", self.model.Status.ACTIVE)
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        if extra_fields["is_superuser"] or extra_fields["is_staff"]:
            # Django privileges are never granted through the normal path (U12).
            raise ValueError("Use create_superuser() (or Django admin) to grant Django staff/superuser access.")
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("role", self.model.Role.ADMIN)
        extra_fields.setdefault("status", self.model.Status.ACTIVE)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields["role"] != self.model.Role.ADMIN:
            raise ValueError("A superuser must have role='admin'.")
        if extra_fields["is_staff"] is not True or extra_fields["is_superuser"] is not True:
            raise ValueError("A superuser must have is_staff=True and is_superuser=True.")
        if extra_fields["status"] != self.model.Status.ACTIVE:
            raise ValueError("A superuser must be active.")
        return self._create_user(email, password, **extra_fields)
