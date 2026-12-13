"""Certificates of completion (Phase 12, BACKEND_PROGRESS.md §4.8).

* Issued exactly once per enrollment: the DB 1-1 plus a row lock on the enrollment; calling issue()
  again returns the existing certificate.
* Automatically when a course is completed while the "Issue certificates automatically" setting is on
  (receiver below). With the setting off, an administrator issues them (Django admin action).
* The code is the only public identifier: EDN-XXXX-XXXX, 8 characters drawn with `secrets` from the
  Crockford base32 alphabet (no I, L, O, U): 32^8 ≈ 1.1 × 10^12 values, never sequential.
* Verification shows only: code, name, course, hours, issue date and whether it is valid.
"""
import re
import secrets
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.dispatch import receiver
from django.utils import timezone

from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.core.services import get_platform_settings
from apps.courses.workflow import Conflict

from .models import Certificate, Enrollment
from .services import certificate_earned, course_completed

A = AuditLog.Action
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32
CODE_RE = re.compile(r"^EDN-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$")


def new_code() -> str:
    chars = "".join(secrets.choice(ALPHABET) for _ in range(8))
    return f"EDN-{chars[:4]}-{chars[4:]}"


def normalise_code(raw) -> str | None:
    """Accept what people type (lower case, spaces, Crockford look-alikes O→0, I/L→1); None if impossible."""
    code = re.sub(r"\s+", "", str(raw or "")).upper().translate(str.maketrans({"O": "0", "I": "1", "L": "1"}))
    if re.fullmatch(r"EDN[0-9A-Z]{8}", code):
        code = f"EDN-{code[3:7]}-{code[7:]}"
    return code if CODE_RE.match(code) else None


def _hours(course) -> Decimal:
    return (Decimal(course.total_duration_seconds or 0) / 3600).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def issue(enrollment, by=None, request=None) -> Certificate:
    """Issue the certificate of a completed enrollment (idempotent)."""
    from . import services_achievements

    with transaction.atomic():
        enrollment = (Enrollment.objects.select_for_update().select_related("course__instructor", "student")
                      .get(pk=enrollment.pk))
        existing = Certificate.objects.filter(enrollment=enrollment).first()
        if existing:
            return existing
        if enrollment.status != Enrollment.Status.COMPLETED:
            raise Conflict("A certificate is issued only when the course is completed.")
        course = enrollment.course
        for _ in range(5):  # a collision is astronomically unlikely; retry anyway
            try:
                with transaction.atomic():
                    cert = Certificate.objects.create(
                        enrollment=enrollment, code=new_code(), issued_at=timezone.now(),
                        student_name=enrollment.student.full_name, course_title=course.title,
                        instructor_name=course.instructor.full_name if course.instructor_id else "", hours=_hours(course))
                break
            except IntegrityError:
                if Certificate.objects.filter(enrollment=enrollment).exists():
                    return Certificate.objects.get(enrollment=enrollment)
        else:
            raise RuntimeError("Could not generate a unique certificate code.")
        audit(A.CERTIFICATE_ISSUED, request=request, actor=by or enrollment.student, target=course,
              metadata={"code": cert.code, "enrollment": enrollment.pk, "student": enrollment.student_id,
                        "automatic": by is None})
        services_achievements.award(enrollment.student, "certified", detail=course.title, when=cert.issued_at)
        transaction.on_commit(lambda: certificate_earned.send(sender=Certificate, enrollment=enrollment, code=cert.code))
    return cert


def revoke(certificate, by, reason="", request=None) -> Certificate:
    with transaction.atomic():
        cert = Certificate.objects.select_for_update().get(pk=certificate.pk)
        if cert.revoked_at is None:
            cert.revoked_at, cert.revoked_reason = timezone.now(), (reason or "")[:200]
            cert.save(update_fields=["revoked_at", "revoked_reason"])
            audit(A.CERTIFICATE_REVOKED, request=request, actor=by, target=cert.enrollment.course,
                  metadata={"code": cert.code, "reason": cert.revoked_reason})
    return cert


def verification(code) -> dict | None:
    """The public answer for a code, or None (unknown and malformed codes look the same)."""
    code = normalise_code(code)
    cert = Certificate.objects.filter(code=code).first() if code else None
    if cert is None:
        return None
    return {"code": cert.code, "valid": cert.is_valid, "student_name": cert.student_name,
            "course_title": cert.course_title, "hours": float(cert.hours), "issued_at": cert.issued_at,
            "revoked": not cert.is_valid}


def certificate_row(cert, request=None) -> dict:
    """The owner's view (progress page): verification link included."""
    path = f"/verify-certificate.html?code={cert.code}"
    return {"id": cert.pk, "code": cert.code, "course_id": cert.enrollment.course_id, "course_title": cert.course_title,
            "student_name": cert.student_name, "instructor_name": cert.instructor_name, "hours": float(cert.hours),
            "issued_at": cert.issued_at, "valid": cert.is_valid,
            "color": cert.enrollment.course.color, "icon": cert.enrollment.course.icon,
            "verify_path": path, "verify_url": request.build_absolute_uri(path) if request else path}


@receiver(course_completed, dispatch_uid="learning.auto_certificate")
def on_course_completed(sender, enrollment, **kwargs):
    if get_platform_settings().auto_issue_certificates:
        issue(enrollment)


def anonymise_student(user) -> int:
    """Account anonymised (Phase 11, §4.12): the public verification page must not show the old name."""
    return Certificate.objects.filter(enrollment__student=user).update(student_name="Deleted user")
