"""Progress follows the curriculum: adding or removing lessons recalculates every enrollment of the
course (deleting a lesson cascades its progress rows first)."""
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.courses.models import Lesson, Module


def _course_id(lesson):
    return Module.objects.filter(pk=lesson.module_id).values_list("course_id", flat=True).first()


@receiver(post_save, sender=Lesson, dispatch_uid="learning.lesson_added")
def lesson_added(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        from .services import recompute_course_progress

        course_id = _course_id(instance)
        if course_id:
            recompute_course_progress(course_id)


@receiver(post_delete, sender=Lesson, dispatch_uid="learning.lesson_removed")
def lesson_removed(sender, instance, **kwargs):
    from .services import recompute_course_progress

    course_id = _course_id(instance)
    if course_id:  # None while the whole module is going away; the module signal below covers it
        recompute_course_progress(course_id)


@receiver(post_delete, sender=Module, dispatch_uid="learning.module_removed")
def module_removed(sender, instance, **kwargs):
    from .services import recompute_course_progress

    recompute_course_progress(instance.course_id)


# --- Phase 12: achievements, certificates, anonymised accounts --------------------------------------------------

from apps.accounts.services import user_anonymised  # noqa: E402

from . import services_achievements, services_certificates  # noqa: E402,F401  (registers the auto-certificate receiver)
from .services import course_completed, lesson_completed  # noqa: E402


@receiver(lesson_completed, dispatch_uid="learning.achievements_lesson")
def achievements_on_lesson(sender, enrollment, lesson, **kwargs):
    services_achievements.on_lesson_completed(enrollment, lesson)


@receiver(course_completed, dispatch_uid="learning.achievements_course")
def achievements_on_course(sender, enrollment, **kwargs):
    services_achievements.on_course_completed(enrollment)


@receiver(user_anonymised, dispatch_uid="learning.anonymise_certificates")
def scrub_certificates(sender, user, **kwargs):
    services_certificates.anonymise_student(user)
