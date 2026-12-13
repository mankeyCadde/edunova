"""Phase 15 hardening: Content-Security-Policy matches what the pages really load, other security
headers, client IP / X-Forwarded-For handling (U118), general rate limits (U119), deploy checks."""
import base64
import hashlib
import json
import re
from unittest import mock

from django.core.cache import cache
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle

from apps.accounts.tests.test_auth_api import API, PASSWORD, BrowserClient
from apps.core import checks, security
from apps.core.audit import client_ip
from apps.core.models import AuditLog

from .test_frontend import FRONTEND, RoleClientsMixin, frontend_pages

INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S)
HANDLER = re.compile(r"\son[a-z]+=\"([^\"]*)\"")
EXTERNAL = re.compile(r"<(script|link)\b[^>]*?(?:src|href)=\"(https?://[^\"]+)\"[^>]*>")


def sha(text):
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


def directives(policy):
    return {d.split()[0]: d.split()[1:] for d in (p.strip() for p in policy.split(";")) if d}


def allowed(sources, url):
    """CSP source matching for the forms used here: a host-only source allows any path on that host;
    a source with a path is an exact file, or a folder when it ends in '/'."""
    def match(s):
        if re.fullmatch(r"https://[^/]+", s):
            return url.split("/")[2] == s.split("/")[2]
        return url == s or (s.endswith("/") and url.startswith(s))
    return any(match(s) for s in sources)


class PagePolicyTests(RoleClientsMixin, TestCase):
    def test_every_page_gets_the_policy_and_it_covers_everything_the_page_loads(self):
        policy = directives(security.page_policy())
        for rel in frontend_pages():
            html = (FRONTEND / rel).read_text(encoding="utf-8")
            with self.subTest(page=rel):
                response = self.get_page(f"/{rel}")
                self.assertEqual(response["Content-Security-Policy"], security.page_policy())
                self.assertEqual(response["Permissions-Policy"], security.PERMISSIONS_POLICY)
                for body in INLINE_SCRIPT.findall(html):
                    self.assertIn(sha(body), policy["script-src"], f"inline script needs a hash: {body[:60]}")
                for handler in HANDLER.findall(html):
                    self.assertIn(sha(handler), policy["script-src"], f"inline handler needs a hash: {handler}")
                for tag, url in EXTERNAL.findall(html):
                    if tag == "script":
                        self.assertTrue(allowed(policy["script-src"], url), url)
                    elif 'rel="stylesheet"' in re.search(rf"<link[^>]*{re.escape(url)}[^>]*>", html).group(0):
                        self.assertTrue(allowed(policy["style-src"], url), url)

    def test_scripts_never_get_unsafe_inline_or_eval_and_nothing_may_frame_the_site(self):
        policy = directives(security.page_policy())
        self.assertNotIn("'unsafe-inline'", policy["script-src"])
        self.assertNotIn("'unsafe-eval'", policy["script-src"])
        self.assertEqual(policy["frame-ancestors"], ["'none'"])
        self.assertEqual(policy["object-src"], ["'none'"])
        self.assertEqual(policy["connect-src"], ["'self'"])
        self.assertEqual(policy["frame-src"], ["https://www.youtube-nocookie.com", "https://player.vimeo.com"])

    def test_frame_sources_are_exactly_the_video_players_the_api_produces(self):
        from apps.courses.video import EMBED_ORIGINS

        self.assertEqual(set(security.VIDEO_FRAMES), set(EMBED_ORIGINS.values()))

    def test_upgrade_insecure_requests_only_with_https_redirect(self):
        self.assertNotIn("upgrade-insecure-requests", self.client.get("/index.html")["Content-Security-Policy"])
        with override_settings(SECURE_SSL_REDIRECT=True):
            self.assertIn("upgrade-insecure-requests", security.policy_for("/index.html"))

    def test_404_page_and_api_and_media_policies(self):
        self.assertEqual(self.client.get("/no-such-page.html")["Content-Security-Policy"], security.page_policy())
        api = self.client.get("/api/v1/health/")
        self.assertEqual(api["Content-Security-Policy"], security.API_POLICY)
        self.assertEqual(security.policy_for("/media/avatars/x.png"), security.MEDIA_POLICY)
        self.assertEqual(security.policy_for("/django-admin/"), security.ADMIN_POLICY)
        self.assertIsNone(security.policy_for("/api/docs/"))  # development-only Swagger UI


class MiddlewareTests(SimpleTestCase):
    def run_middleware(self, path, response):
        return security.SecurityHeadersMiddleware(lambda request: response)(RequestFactory().get(path))

    def test_a_view_that_sets_its_own_policy_keeps_it(self):
        own = HttpResponse()
        own["Content-Security-Policy"] = "default-src 'none'; sandbox"
        self.assertEqual(self.run_middleware("/api/v1/learn/resources/1/download/", own)["Content-Security-Policy"],
                         "default-src 'none'; sandbox")

    @override_settings(CSP_REPORT_ONLY=True)
    def test_report_only_mode(self):
        response = self.run_middleware("/index.html", HttpResponse())
        self.assertNotIn("Content-Security-Policy", response)
        self.assertEqual(response["Content-Security-Policy-Report-Only"], security.page_policy())

    @override_settings(CSP_ENABLED=False)
    def test_can_be_switched_off_but_permissions_policy_stays(self):
        response = self.run_middleware("/index.html", HttpResponse())
        self.assertNotIn("Content-Security-Policy", response)
        self.assertEqual(response["Permissions-Policy"], security.PERMISSIONS_POLICY)


class ClientAddressTests(TestCase):
    """U118: X-Forwarded-For is a header any client can send. It is only believed for the configured
    number of trusted proxies, so it can't be used to escape per-IP limits or fake audit addresses."""

    def setUp(self):
        cache.clear()

    def request(self, xff=None, remote="203.0.113.9"):
        extra = {"REMOTE_ADDR": remote}
        if xff is not None:
            extra["HTTP_X_FORWARDED_FOR"] = xff
        return RequestFactory().get("/", **extra)

    def test_without_proxies_the_header_is_ignored(self):
        self.assertEqual(client_ip(self.request("1.2.3.4")), "203.0.113.9")

    def test_behind_one_proxy_the_address_the_proxy_added_is_used(self):
        with override_settings(REST_FRAMEWORK={"NUM_PROXIES": 1}):
            self.assertEqual(client_ip(self.request("6.6.6.6, 198.51.100.7")), "198.51.100.7")  # 6.6.6.6 was forged
            self.assertEqual(client_ip(self.request("not-an-ip")), "203.0.113.9")  # malformed → connection address

    def test_a_forged_header_does_not_escape_the_login_ip_limit(self):
        client = BrowserClient()
        client.boot()
        statuses = []
        for i in range(11):
            response = client.post(f"{API}/login/", json.dumps({"email": f"user{i}@edunova.so", "password": "Wrong-Passw0rd!"}),
                                   content_type="application/json",
                                   headers={"X-CSRFToken": client.cookies["csrftoken"].value, "X-Forwarded-For": f"10.0.0.{i}"})
            statuses.append(response.status_code)
        self.assertEqual(statuses[:10], [400] * 10)
        self.assertEqual(statuses[10], 429)

    def test_audit_rows_record_the_real_address(self):
        client = BrowserClient()
        client.boot()
        client.post(f"{API}/login/", json.dumps({"email": "ghost@edunova.so", "password": "Wrong-Passw0rd!"}),
                    content_type="application/json",
                    headers={"X-CSRFToken": client.cookies["csrftoken"].value, "X-Forwarded-For": "6.6.6.6"})
        row = AuditLog.objects.order_by("-id").first()
        self.assertEqual(row.ip_address, "127.0.0.1")


class GeneralRateLimitTests(TestCase):
    """U119: endpoints without their own throttle still have a general limit (real rates are high;
    they are lowered here to see them work)."""

    def setUp(self):
        cache.clear()

    def test_visitors_are_limited_per_address(self):
        with mock.patch.dict(AnonRateThrottle.THROTTLE_RATES, {"anon": "3/min"}):
            statuses = [self.client.get("/api/v1/categories/").status_code for _ in range(4)]
        self.assertEqual(statuses, [200, 200, 200, 429])

    def test_signed_in_users_are_limited_per_account(self):
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.create_user("rate@limit.test", PASSWORD)
        self.client.force_login(user)
        with mock.patch.dict(UserRateThrottle.THROTTLE_RATES, {"user": "2/min"}):
            statuses = [self.client.get("/api/v1/auth/me/").status_code for _ in range(3)]
        self.assertEqual(statuses, [200, 200, 429])

    def test_default_rates_and_settings(self):
        from django.conf import settings

        from config.settings import base

        self.assertEqual(base.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["anon"], "600/min")
        self.assertEqual(base.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["user"], "1200/min")
        self.assertEqual(base.REST_FRAMEWORK["NUM_PROXIES"], 0)
        self.assertIn("rest_framework.throttling.AnonRateThrottle", settings.REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"])


class DeployCheckTests(SimpleTestCase):
    def test_per_process_cache_is_reported_unless_single_process(self):
        locmem = {"default": {"BACKEND": checks.LOCMEM, "LOCATION": "x"}}
        with override_settings(CACHES=locmem, SINGLE_PROCESS_SERVER=False):
            self.assertEqual([w.id for w in checks.shared_cache(None)], ["core.W001"])
        with override_settings(CACHES=locmem, SINGLE_PROCESS_SERVER=True):
            self.assertEqual(checks.shared_cache(None), [])
        shared = {"default": {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": "/tmp/x"}}
        with override_settings(CACHES=shared):
            self.assertEqual(checks.shared_cache(None), [])

    def test_csp_off_or_report_only_is_reported(self):
        self.assertEqual(checks.content_security_policy(None), [])
        with override_settings(CSP_REPORT_ONLY=True):
            self.assertEqual([w.id for w in checks.content_security_policy(None)], ["core.W002"])
        with override_settings(CSP_ENABLED=False):
            self.assertEqual([w.id for w in checks.content_security_policy(None)], ["core.W002"])
