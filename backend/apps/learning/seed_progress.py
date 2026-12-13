"""Demo seeder for certificates, reviews and achievements (Phase 12) — DEMO DATABASE ONLY.

Runs after every other seeder (it needs completions, quiz attempts and study days):
* a certificate for every completed enrollment, through the real `issue()` service (codes are random),
  dated at the completion like a real automatic issue;
* reviews from students enrolled in the course, through the real review service, so the cached course
  ratings are computed (the demo student leaves course 8 unreviewed to try the form);
* achievements re-evaluated from the seeded records (`evaluate()`), never typed in.
Idempotent: re-running changes nothing that already exists.
"""
from datetime import timedelta

from django.utils import timezone

from apps.courses.models import CourseReview
from apps.courses.services import recompute_rating

from . import services_achievements as achievements
from . import services_certificates as certificates
from . import services_reviews as reviews
from .models import Certificate, Enrollment

# (user key, course id, rating, comment, days ago)
REVIEWS = [
    ("student", 3, 5, "Clear explanations and practical Figma exercises. The auto-layout module finally made it click for me.", 18),
    ("layla", 3, 5, "Great pace for a beginner. I redesigned my portfolio during the course.", 6),
    ("fartun", 3, 4, "Very good overall; I would like a few more real client briefs to practise on.", 3),
    ("fartun", 1, 5, "The best introduction to HTML and CSS I have taken. The projects are realistic.", 2),
    ("bashir", 1, 4, "Solid course. The JavaScript section moves quickly, so take notes.", 4),
    ("nimco", 1, 5, "", 9),
    ("ifrah", 2, 5, "Pandas finally makes sense. The cleaning exercises use messy, realistic data.", 5),
    ("omar", 2, 4, "Good content; a little more NumPy practice would help.", 1),
    ("sagal", 11, 5, "Short and focused. I built a responsive landing page by the end.", 7),
    ("fartun", 11, 4, "Helpful grid examples.", 2),
    ("nimco", 8, 4, "Useful templates for essays and slides.", 8),
    ("bashir", 9, 5, "Async/await and the event loop explained properly, with diagrams.", 3),
    ("bashir", 14, 4, "Clear normalisation examples. I would add more exercises on joins.", 6),
    ("ifrah", 10, 3, "Good basics, but the probability part needs more worked examples.", 10),
    ("omar", 4, 5, "Hands-on labs are excellent and the legal/ethical framing is clear.", 12),
]


def run(ctx):
    now = timezone.now()
    for enrollment in Enrollment.objects.filter(status=Enrollment.Status.COMPLETED).select_related("course__instructor", "student"):
        existed = Certificate.objects.filter(enrollment=enrollment).exists()
        cert = certificates.issue(enrollment)
        if not existed and enrollment.completed_at:
            Certificate.objects.filter(pk=cert.pk).update(issued_at=enrollment.completed_at)
        ctx.count("certificates", not existed)

    touched = set()
    for key, course_id, rating, comment, days_ago in REVIEWS:
        user = ctx.users.get(key)
        enrollment = Enrollment.objects.filter(student=user, course_id=course_id).select_related("course").first() if user else None
        if enrollment is None:
            continue
        if CourseReview.objects.filter(course_id=course_id, student=user).exists():
            ctx.count("reviews", False)
            continue
        review = reviews.create(user, enrollment.course, rating, comment)
        when = max(now - timedelta(days=days_ago), enrollment.enrolled_at)
        CourseReview.objects.filter(pk=review.pk).update(created_at=when, updated_at=when)
        touched.add(course_id)
        ctx.count("reviews", True)
    for course_id in touched:
        recompute_rating(course_id)

    for user in {e.student for e in Enrollment.objects.select_related("student")}:
        before = user.achievements.count()
        achievements.evaluate(user)
        ctx.count("achievements", user.achievements.count() > before)
