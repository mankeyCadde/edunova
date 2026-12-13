"""Admin dashboard (daily active users), system health and platform reports."""
import shutil
import time
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate, TruncMonth

from apps.core import mail
from apps.core.models import AuditLog
from apps.courses.models import Category, Course, Lesson
from apps.learning.models import Certificate, Enrollment, SimulatedPurchase, StudyActivity

from .common import REAL_REVENUE, month_starts, per_month, start_of, today, zone

DAU_DAYS = 30
STORAGE_WARNING = 85  # % of the disk used


def daily_active_users(days=DAU_DAYS):
    """Distinct users per platform day who signed in or studied (login audit rows ∪ study activity).
    Sessions last for days, so a student who studies without signing in again is still counted."""
    first = today() - timedelta(days=days - 1)
    active = {}
    logins = (AuditLog.objects.filter(action=AuditLog.Action.LOGIN_SUCCEEDED, outcome=AuditLog.Outcome.SUCCESS,
                                      actor_id__isnull=False, created_at__gte=start_of(first))
              .annotate(d=TruncDate("created_at", tzinfo=zone())).values_list("d", "actor_id").distinct())
    for d, uid in logins:
        active.setdefault(d, set()).add(uid)
    for d, uid in StudyActivity.objects.filter(date__gte=first, seconds__gt=0).values_list("date", "student_id"):
        active.setdefault(d, set()).add(uid)
    return [{"date": first + timedelta(days=i), "users": len(active.get(first + timedelta(days=i), ()))}
            for i in range(days)]


def _database():
    started = time.perf_counter()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        ok = True
    except Exception:  # noqa: BLE001 — reported as "down", never raised to the page
        ok = False
    latency = round((time.perf_counter() - started) * 1000, 1)
    name = settings.DATABASES["default"].get("NAME")
    size = Path(name).stat().st_size if connection.vendor == "sqlite" and name and Path(str(name)).exists() else None
    usage = None
    try:
        disk = shutil.disk_usage(Path(str(name)).parent if size is not None else settings.BASE_DIR)
        usage = round(disk.used * 100 / disk.total)
    except OSError:
        pass
    return ok, latency, size, usage


def health(started=None):
    """Checks this server can really make. Nothing is invented: what can't be measured says so."""
    ok, db_ms, size, usage = _database()
    email_real = mail.delivery_mode() == "smtp"
    video_lessons = Lesson.objects.exclude(video_url="").count()
    checks = [
        {"key": "api", "name": "API server", "status": "operational",
         "detail": f"Response time {round((time.perf_counter() - started) * 1000) if started else 0} ms"},
        {"key": "database", "name": "Database", "status": "operational" if ok and (usage or 0) < STORAGE_WARNING
         else "degraded" if ok else "down",
         "detail": (f"Storage {usage}% used" if usage is not None else "Storage unknown")
         + (f" · {round(size / 1048576, 1)} MB" if size is not None else "") + f" · query {db_ms} ms"},
        {"key": "video", "name": "Video streaming", "status": "external",
         "detail": f"YouTube / Vimeo embeds · {video_lessons} video lesson{'' if video_lessons == 1 else 's'}"},
        {"key": "email", "name": "Email service", "status": "operational" if email_real else "not_configured",
         "detail": "SMTP configured (delivery not tracked)" if email_real
         else "Development mode: emails are written to the server log"},
    ]
    worst = "down" if any(c["status"] == "down" for c in checks) else \
        "degraded" if any(c["status"] in ("degraded", "not_configured") for c in checks) else "operational"
    return {"status": worst, "checks": checks}


def reports(months=12) -> dict:
    User = get_user_model()
    since = start_of(month_starts(months)[0])
    users = per_month(User.objects.exclude(deleted_at__isnull=False), "date_joined", months)
    enrollments = per_month(Enrollment.objects.all(), "enrolled_at", months)
    certificates = per_month(Certificate.objects.all(), "issued_at", months)
    sales_rows = (SimulatedPurchase.objects.filter(created_at__gte=since)
                  .annotate(m=TruncMonth("created_at", tzinfo=zone())).values("m").annotate(t=Sum("list_price"), n=Count("pk")))
    sales_by_month = {(r["m"].date() if hasattr(r["m"], "date") else r["m"]): r for r in sales_rows}
    sold = dict(SimulatedPurchase.objects.filter(created_at__gte=since).aggregate(total=Sum("list_price"), count=Count("pk")))
    by_category = (Category.objects.annotate(n=Count("courses__enrollments", filter=Q(courses__enrollments__enrolled_at__gte=since)))
                   .order_by("-n", "name"))
    cat_total = sum(c.n for c in by_category)
    top = (Course.objects.published().select_related("instructor")
           .order_by("-students_count", "-rating_count", "title")[:6])
    sim_by_course = dict(SimulatedPurchase.objects.filter(course__in=[c.pk for c in top])
                         .values_list("course").annotate(t=Sum("list_price")))
    return {
        "months": months,
        "per_month": [{"month": u["month"], "users": u["count"], "enrollments": e["count"], "certificates": c["count"],
                       "revenue": REAL_REVENUE,
                       "simulated_sales": float(sales_by_month.get(u["month"], {}).get("t") or 0),
                       "simulated_sales_count": sales_by_month.get(u["month"], {}).get("n", 0)}
                      for u, e, c in zip(users, enrollments, certificates)],
        "totals": {"users": sum(r["count"] for r in users), "enrollments": sum(r["count"] for r in enrollments),
                   "certificates": sum(r["count"] for r in certificates), "revenue": REAL_REVENUE,
                   "simulated_sales": float(sold["total"] or 0), "simulated_sales_count": sold["count"]},
        "categories": [{"id": c.slug, "name": c.name, "enrollments": c.n,
                        "percent": round(c.n * 100 / cat_total) if cat_total else 0} for c in by_category],
        "top_courses": [{"id": c.pk, "title": c.title, "instructor": c.instructor.full_name,
                         "students": c.students_count, "rating": float(c.rating_avg) if c.rating_avg is not None else None,
                         "price": float(c.price), "revenue": REAL_REVENUE,
                         "simulated_sales": float(sim_by_course.get(c.pk) or 0)} for c in top],
    }
