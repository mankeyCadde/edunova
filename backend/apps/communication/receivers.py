"""Notifications for events raised by earlier apps (communication imports them; they never import it).

Every notification key names the event (a grade record, a decision, an enrollment...), so a signal that is
delivered twice notifies once. All events arrive after the originating transaction committed.
"""
from django.contrib.auth import get_user_model
from django.dispatch import receiver

from apps.accounts.services import instructor_application_decided
from apps.assignments.models import GradeRecord
from apps.assignments.services import assignment_submitted, resubmission_requested, submission_graded
from apps.courses.models import CourseReviewDecision
from apps.courses.workflow import course_approved, course_archived, course_rejected, course_submitted
from apps.learning.models import Enrollment
from apps.learning.services import certificate_earned, student_enrolled

from . import services
from .models import Notification

T = Notification.Type
User = get_user_model()


def _points(value):
    if value is None:
        return "—"
    return f"{value:g}" if isinstance(value, float) else str(value)


@receiver(student_enrolled, dispatch_uid="communication.enrolled")
def on_enrolled(sender, enrollment, **kwargs):
    course = enrollment.course
    if course.instructor_id:
        services.notify(course.instructor, T.ENROLLMENT, key=f"enrollment:{enrollment.pk}",
                        actor_name=enrollment.student.full_name, message="enrolled in", target_title=course.title,
                        link="students.html")


@receiver(assignment_submitted, dispatch_uid="communication.submitted")
def on_submitted(sender, submission, **kwargs):
    assignment = submission.assignment
    instructor = assignment.course.instructor
    if instructor:
        services.notify(instructor, T.SUBMISSION, key=f"submission:{submission.pk}",
                        actor_name=submission.student.full_name, message="submitted", target_title=assignment.title,
                        detail="(late)" if submission.is_late else "", link="assignments.html")


def _latest_record(submission, action=None):
    qs = GradeRecord.objects.filter(submission=submission)
    if action:
        qs = qs.filter(action=action)
    return qs.order_by("-created_at", "-pk").first()


@receiver(submission_graded, dispatch_uid="communication.graded")
def on_graded(sender, submission, notify=True, **kwargs):
    if not notify:
        return  # the grader unticked "Notify student"
    record = _latest_record(submission)
    if record is None:
        return
    regraded = record.action == GradeRecord.Action.REGRADED
    services.notify(submission.student, T.GRADE, key=f"grade:{record.pk}",
                    message="Your grade for" if regraded else "Your assignment",
                    target_title=submission.assignment.title,
                    detail=f"{'was updated' if regraded else 'was graded'}: "
                           f"{_points(submission.points_awarded)}/{submission.points_snapshot}",
                    link=f"assignments.html?id={submission.assignment_id}")


@receiver(resubmission_requested, dispatch_uid="communication.resubmission")
def on_resubmission(sender, submission, notify=True, **kwargs):
    if not notify:
        return
    record = _latest_record(submission, GradeRecord.Action.RESUBMISSION_REQUESTED)
    if record is None:
        return
    services.notify(submission.student, T.RESUBMISSION, key=f"resubmission:{record.pk}",
                    actor_name=record.grader_name, message="asked you to revise and resubmit",
                    target_title=submission.assignment.title,
                    detail=f"(new deadline {submission.resubmit_until:%b %d})" if submission.resubmit_until else "",
                    link=f"assignments.html?id={submission.assignment_id}")


@receiver(course_submitted, dispatch_uid="communication.course_submitted")
def on_course_submitted(sender, course, by, revision=None, **kwargs):
    # One review round per submission: the round number is how many decisions the course has had before.
    stamp = CourseReviewDecision.objects.filter(course=course).count()
    message = "submitted changes to a published course for review:" if revision else "submitted a course for review:"
    for admin in User.objects.filter(role=User.Role.ADMIN, status=User.Status.ACTIVE, is_active=True):
        services.notify(admin, T.COURSE_SUBMITTED, key=f"course_submitted:{course.pk}:{stamp}",
                        actor_name=by.full_name, message=message, target_title=course.title,
                        link="courses.html")


@receiver(course_approved, dispatch_uid="communication.course_approved")
def on_course_approved(sender, course, by, decision=None, **kwargs):
    if decision is None or course.instructor_id is None or course.instructor_id == by.pk:
        return  # published directly (approval switched off): nobody else to tell
    detail = ("— your changes were approved and are now live." if decision.revision_id
              else "was approved and is now published.")
    services.notify(course.instructor, T.COURSE_APPROVED, key=f"course_decision:{decision.pk}",
                    message="Your course", target_title=course.title, detail=detail, link="courses.html")


@receiver(course_rejected, dispatch_uid="communication.course_rejected")
def on_course_rejected(sender, course, by, decision, **kwargs):
    if course.instructor_id is None:
        return
    reason = decision.get_reason_display() if decision.reason else ""
    services.notify(course.instructor, T.COURSE_REJECTED, key=f"course_decision:{decision.pk}",
                    message="Your course", target_title=course.title,
                    detail=(f"— your changes were not approved{f' ({reason})' if reason else ''}. Students still see the "
                            "approved version. See the reviewer's message." if decision.revision_id else
                            f"was not approved{f' ({reason})' if reason else ''}. See the reviewer's message."),
                    link="courses.html")


@receiver(certificate_earned, dispatch_uid="communication.certificate")
def on_certificate(sender, enrollment, code="", **kwargs):
    services.notify(enrollment.student, T.CERTIFICATE, key=f"certificate:{enrollment.pk}",
                    message="You earned a certificate for", target_title=enrollment.course.title,
                    link="progress.html")


@receiver(instructor_application_decided, dispatch_uid="communication.application")
def on_application(sender, user, approved, by=None, reason="", **kwargs):
    services.application_decided(user, approved, reason)


@receiver(course_archived, dispatch_uid="communication.course_archived")
def on_course_archived(sender, course, by, previous_status="", **kwargs):
    """Enrolled students keep access to an archived course; they are told it left the catalog."""
    if previous_status != "published":
        return
    enrollments = Enrollment.objects.filter(course=course).select_related("student")
    for enrollment in enrollments.iterator():
        services.notify(enrollment.student, T.COURSE_ARCHIVED, key=f"course_archived:{course.pk}:{enrollment.pk}",
                        message="The course", target_title=course.title,
                        detail="is no longer in the catalog. You keep access to it and your progress.",
                        link="my-courses.html")
    if course.instructor_id and course.instructor_id != by.pk:
        services.notify(course.instructor, T.COURSE_ARCHIVED, key=f"course_archived:{course.pk}:owner",
                        message="An administrator archived your course", target_title=course.title,
                        detail="It is no longer in the catalog.", link="courses.html")
