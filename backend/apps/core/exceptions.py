"""One error format for the whole API, so the frontend can show toasts and field errors:

    {"detail": "Human readable message", "errors": {"fieldName": ["message", ...]}}
"""
import math

from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.views import exception_handler as drf_exception_handler

DEFAULT_VALIDATION_MESSAGE = "Please check the highlighted fields and try again."


def api_exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # unexpected error: Django returns a 500 (JSON via handler500 for /api/)

    data = response.data
    if isinstance(exc, ValidationError):
        if isinstance(data, dict):
            errors = dict(data)
            non_field = errors.pop("non_field_errors", None)
            detail = str(non_field[0]) if non_field else DEFAULT_VALIDATION_MESSAGE
        else:
            errors = {}
            detail = str(data[0]) if data else DEFAULT_VALIDATION_MESSAGE
        response.data = {"detail": detail, "errors": errors}
    elif isinstance(exc, Throttled):
        wait = math.ceil(exc.wait) if exc.wait else None
        detail = "Too many attempts. Please wait a moment and try again."
        if wait:
            unit = f"{wait} second{'s' if wait != 1 else ''}" if wait < 120 else f"{math.ceil(wait / 60)} minutes"
            detail = f"Too many attempts. Please try again in {unit}."
        response.data = {"detail": detail, "errors": {}}
    else:
        detail = data.get("detail") if isinstance(data, dict) else data
        response.data = {"detail": str(detail) if detail is not None else "Request failed.", "errors": {}}
    return response
