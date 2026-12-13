"""Admin user management serializers (Phase 11). Inputs are strict (unknown fields -> 400): a crafted
request can't set is_staff, is_superuser, passwords or anything else that isn't listed here."""
from rest_framework import serializers

from .models import User
from .serializers import ROLE_LABELS


class StrictInput(serializers.Serializer):
    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            unknown = sorted(set(data.keys()) - set(self.fields))
            if unknown:
                raise serializers.ValidationError({name: ["Unknown field."] for name in unknown})
        return super().to_internal_value(data)


class UserCreateInput(StrictInput):
    name = serializers.CharField(min_length=3, max_length=150, trim_whitespace=True)
    email = serializers.EmailField(max_length=254)
    role = serializers.ChoiceField(choices=User.Role.choices)
    status = serializers.ChoiceField(choices=User.Status.choices, default=User.Status.ACTIVE)
    invite = serializers.BooleanField(default=True)


class UserUpdateInput(StrictInput):
    name = serializers.CharField(min_length=3, max_length=150, trim_whitespace=True, required=False)
    email = serializers.EmailField(max_length=254, required=False)
    role = serializers.ChoiceField(choices=User.Role.choices, required=False)
    status = serializers.ChoiceField(choices=User.Status.choices, required=False)


class DeclineInput(StrictInput):
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


def user_row(user, actor=None):
    """One row of the users table (admin/users.html). `courses`: courses taught (instructors) or enrolled
    (students), annotated by the view."""
    return {
        "id": user.pk, "name": user.full_name, "first_name": user.first_name, "last_name": user.last_name,
        "email": user.email, "role": user.role, "role_label": ROLE_LABELS.get(user.role, user.role),
        "status": user.status, "color": user.avatar_color, "courses": getattr(user, "courses", 0),
        "joined": user.date_joined, "last_seen_at": user.last_seen_at,
        "django_admin": user.is_staff or user.is_superuser,
        "is_me": actor is not None and actor.pk == user.pk,
    }


def application_row(user):
    profile = getattr(user, "instructor_profile", None)
    return {
        "id": user.pk, "name": user.full_name, "email": user.email, "color": user.avatar_color,
        "applied_at": user.date_joined,
        "headline": profile.headline if profile else "", "expertise": profile.expertise if profile else "",
        "years_experience": profile.years_experience if profile else None,
        "note": profile.application_note if profile else "",
    }
