from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from .models import Course, CourseReview, Lesson, LessonResource, Module
from .services import parse_duration_label, recompute_course_stats, recompute_rating, unique_course_slug


@receiver(pre_save, sender=Course, dispatch_uid="courses.course_slug")
def ensure_slug(sender, instance, raw=False, **kwargs):
    if not raw and not instance.slug:
        instance.slug = unique_course_slug(instance.title, exclude_pk=instance.pk)


@receiver(pre_save, sender=Lesson, dispatch_uid="courses.lesson_duration")
def derive_duration(sender, instance, raw=False, **kwargs):
    if not raw and instance.duration_label and not instance.duration_seconds:
        instance.duration_seconds = parse_duration_label(instance.duration_label)


@receiver(post_save, sender=Lesson, dispatch_uid="courses.lesson_saved")
@receiver(post_delete, sender=Lesson, dispatch_uid="courses.lesson_deleted")
def lesson_changed(sender, instance, raw=False, **kwargs):
    if raw:
        return
    course_id = Module.objects.filter(pk=instance.module_id).values_list("course_id", flat=True).first()
    course = Course.objects.filter(pk=course_id).first() if course_id else None
    if course is not None:  # None while a whole module/course is being deleted (cascade)
        recompute_course_stats(course)


@receiver(post_delete, sender=Module, dispatch_uid="courses.module_deleted")
def module_deleted(sender, instance, **kwargs):
    course = Course.objects.filter(pk=instance.course_id).first()
    if course is not None:
        recompute_course_stats(course)


# --- Stored files follow their rows (Phase 6) ------------------------------------------------------------------
# Deleting a course, lesson or material (directly or by cascade) removes its file from storage,
# but only once the database transaction has committed (a rolled-back delete keeps the file).

def _delete_file_on_commit(field_file):
    if field_file and field_file.name:
        storage, name = field_file.storage, field_file.name
        transaction.on_commit(lambda: storage.delete(name))


@receiver(post_delete, sender=LessonResource, dispatch_uid="courses.resource_file_cleanup")
def resource_deleted(sender, instance, **kwargs):
    _delete_file_on_commit(instance.file)


@receiver(post_delete, sender=Course, dispatch_uid="courses.thumbnail_cleanup")
def course_deleted(sender, instance, **kwargs):
    _delete_file_on_commit(instance.thumbnail)


@receiver(post_save, sender=CourseReview, dispatch_uid="courses.review_saved")
@receiver(post_delete, sender=CourseReview, dispatch_uid="courses.review_deleted")
def review_changed(sender, instance, raw=False, **kwargs):
    """Phase 12: the rating cache always follows the review rows (API, Django admin, cascades)."""
    if not raw:
        recompute_rating(instance.course_id)
