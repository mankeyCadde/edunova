"""Local development settings."""
from .base import *  # noqa: F401,F403
from .base import REST_FRAMEWORK, env_bool

DEBUG = env_bool("DJANGO_DEBUG", True)
API_DOCS_ENABLED = env_bool("API_DOCS_ENABLED", True)

# Browsable API is handy while developing (still camelCase).
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_RENDERER_CLASSES": [
        "djangorestframework_camel_case.render.CamelCaseJSONRenderer",
        "djangorestframework_camel_case.render.CamelCaseBrowsableAPIRenderer",
    ],
}
