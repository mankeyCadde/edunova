"""Phase 0: API infrastructure (health, error format, camelCase, docs, admin routing)."""
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework import serializers
from rest_framework.exceptions import NotAuthenticated, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from rest_framework.views import APIView

from apps.core.exceptions import DEFAULT_VALIDATION_MESSAGE, api_exception_handler


class HealthEndpointTests(TestCase):  # requests go through middleware that reads PlatformSettings
    def test_health_ok(self):
        response = self.client.get("/api/v1/health/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("application/json"))
        self.assertEqual(response.json(), {"status": "ok"})

    def test_health_rejects_other_methods_with_json_error(self):
        response = self.client.post("/api/v1/health/")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(set(response.json()), {"detail", "errors"})

    def test_unknown_api_paths_return_json_404(self):
        for url in ("/api/v1/nope/", "/api/", "/api", "/api/v2/health/"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json(), {"detail": "Not found.", "errors": {}})


class DjangoAdminRoutingTests(TestCase):  # requests go through middleware that reads PlatformSettings
    def test_django_admin_lives_at_django_admin(self):
        response = self.client.get("/django-admin/")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/django-admin/login/"))

    def test_django_admin_login_sends_visitors_to_the_lms_sign_in(self):  # U130: no unthrottled password form
        response = self.client.get("/django-admin/login/")
        self.assertRedirects(response, "/login.html?next=/django-admin/", fetch_redirect_response=False)


class ApiDocsTests(TestCase):  # requests go through middleware that reads PlatformSettings
    @override_settings(API_DOCS_ENABLED=True)
    def test_docs_available_when_enabled(self):
        schema = self.client.get("/api/schema/")
        self.assertEqual(schema.status_code, 200)
        self.assertIn(b"/api/v1/health/", schema.content)
        self.assertEqual(self.client.get("/api/docs/").status_code, 200)

    @override_settings(API_DOCS_ENABLED=False)
    def test_docs_hidden_when_disabled(self):
        self.assertEqual(self.client.get("/api/schema/").status_code, 404)
        self.assertEqual(self.client.get("/api/docs/").status_code, 404)


class ErrorFormatTests(SimpleTestCase):
    def handle(self, exc):
        return api_exception_handler(exc, {})

    def test_field_validation_errors(self):
        response = self.handle(ValidationError({"email": ["Enter a valid email address."]}))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], DEFAULT_VALIDATION_MESSAGE)
        self.assertEqual(response.data["errors"], {"email": ["Enter a valid email address."]})

    def test_non_field_error_becomes_detail(self):
        response = self.handle(ValidationError({"non_field_errors": ["Invalid email or password."]}))
        self.assertEqual(response.data, {"detail": "Invalid email or password.", "errors": {}})

    def test_list_validation_error(self):
        response = self.handle(ValidationError(["Course is full."]))
        self.assertEqual(response.data, {"detail": "Course is full.", "errors": {}})

    def test_auth_errors(self):
        self.assertEqual(self.handle(NotAuthenticated()).status_code, 401)
        denied = self.handle(PermissionDenied("Instructors only."))
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.data, {"detail": "Instructors only.", "errors": {}})


# --- Throwaway views to exercise global DRF settings ------------------------------------------


class _EchoSerializer(serializers.Serializer):
    last_lesson = serializers.CharField()
    course_id = serializers.IntegerField()


class _EchoView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = _EchoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response({"received": serializer.validated_data, "nested_value": {"last_accessed": "today"}})


class _DefaultProtectedView(APIView):
    """No permission override, so the global default (IsAuthenticated) applies."""

    def get(self, request):
        return Response({"secret": True})


class GlobalDrfSettingsTests(SimpleTestCase):
    factory = APIRequestFactory()

    def test_camel_case_in_and_out(self):
        request = self.factory.post("/x/", {"lastLesson": "Flexbox", "courseId": 3}, format="json")
        response = _EchoView.as_view()(request)
        response.render()
        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(
            response.content,
            {"received": {"lastLesson": "Flexbox", "courseId": 3}, "nestedValue": {"lastAccessed": "today"}},
        )

    def test_validation_errors_use_camel_case_field_names(self):
        request = self.factory.post("/x/", {"lastLesson": "Flexbox"}, format="json")
        response = _EchoView.as_view()(request)
        response.render()
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {"detail": DEFAULT_VALIDATION_MESSAGE, "errors": {"courseId": ["This field is required."]}},
        )

    def test_endpoints_require_login_by_default(self):
        request = self.factory.get("/x/")
        response = _DefaultProtectedView.as_view()(request)
        response.render()
        # 401 (not 403) since Phase 2: "not logged in" must be distinguishable from "not allowed".
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["WWW-Authenticate"], 'Session realm="api"')
        self.assertNotIn(b"secret", response.content)
