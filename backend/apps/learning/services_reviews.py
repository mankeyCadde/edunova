"""Course reviews (Phase 12). The model lives in courses (CourseReview); the rules need enrollments, so the
service lives here (learning may import courses, never the other way round).

* Only an active student enrolled in the course (published, or archived and still accessible) may review.
* One review per student and course (DB unique): a second POST is 409; the author edits or deletes it.
* The rating cache on Course is recomputed by courses.signals on every save/delete (Django admin too).
* Public lists show a short name ("Amina Y."), never an email.
"""
from django.db import IntegrityError, transaction
from django.db.models import Count

from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.courses.models import Course, CourseReview
from apps.courses.workflow import Conflict

from .models import Enrollment
from .services import ACCESSIBLE_STATUSES, is_active_student

A = AuditLog.Action
NOT_ENROLLED = "Only students enrolled in this course can review it."


def public_name(user) -> str:
    if getattr(user, "deleted_at", None):
        return "Deleted user"
    first, last = (user.first_name or "").strip(), (user.last_name or "").strip()
    return f"{first} {last[:1]}.".strip() if last else (first or "Student")


def enrollment_for(user, course) -> Enrollment | None:
    if not is_active_student(user) or course.status not in ACCESSIBLE_STATUSES:
        return None
    return Enrollment.objects.filter(student=user, course=course).first()


def create(user, course, rating, comment="", request=None) -> CourseReview:
    if enrollment_for(user, course) is None:
        raise Conflict(NOT_ENROLLED)
    try:
        with transaction.atomic():
            review = CourseReview.objects.create(course=course, student=user, rating=rating, comment=comment)
    except IntegrityError:
        raise Conflict("You have already reviewed this course. Edit your review instead.")
    audit(A.REVIEW_CREATED, request=request, actor=user, target=course, metadata={"review": review.pk, "rating": rating})
    return review


def update(review, rating=None, comment=None, request=None) -> CourseReview:
    if enrollment_for(review.student, review.course) is None:
        raise Conflict(NOT_ENROLLED)
    changed = {}
    if rating is not None and rating != review.rating:
        changed["rating"], review.rating = [review.rating, rating], rating
    if comment is not None and comment != review.comment:
        changed["comment"], review.comment = True, comment
    if changed:
        review.save()
        audit(A.REVIEW_UPDATED, request=request, actor=review.student, target=review.course,
              metadata={"review": review.pk, **({"rating": changed["rating"]} if "rating" in changed else {}),
                        "comment_changed": "comment" in changed})
    return review


def delete(review, by, request=None):
    course, pk = review.course, review.pk
    review.delete()
    audit(A.REVIEW_DELETED, request=request, actor=by, target=course,
          metadata={"review": pk, "by_author": by.pk == review.student_id})


def summary(course) -> dict:
    counts = dict(CourseReview.objects.filter(course=course).values_list("rating").annotate(n=Count("id")))
    total = sum(counts.values())
    return {
        "average": float(course.rating_avg) if course.rating_avg is not None else None,
        "count": total,
        "distribution": [{"stars": s, "count": counts.get(s, 0), "percent": round(counts.get(s, 0) * 100 / total) if total else 0}
                         for s in (5, 4, 3, 2, 1)],
    }


def review_row(review, user=None) -> dict:
    return {"id": review.pk, "name": public_name(review.student), "color": review.student.avatar_color,
            "rating": review.rating, "comment": review.comment, "created_at": review.created_at,
            "updated_at": review.updated_at, "mine": bool(user and user.is_authenticated and user.pk == review.student_id)}


def visible_course(user, pk) -> Course | None:
    """Reviews follow the course page: published for everyone (owner/admin also see their drafts)."""
    return Course.objects.visible_to(user).filter(pk=pk).first()
