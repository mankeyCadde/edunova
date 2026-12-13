"""Hooks into earlier apps (they never import this app):

* stored files follow their rows: deleting an attachment or a submission file (directly or by cascade)
  removes it from private storage once the transaction has committed;
* courses.workflow.course_duplicated -> copy the source course's assignments into the clone;
* learning.services.manual_completion_guards -> a lesson that holds an active assignment is completed by
  submitting it (or by a passing grade, when the assignment says so), not by "Mark as complete".
"""
from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from apps.courses.workflow import course_duplicated
from apps.learning import services as learning

from . import services
from .models import AssignmentAttachment, SubmissionFile


def _delete_file_on_commit(field_file):
    if field_file and field_file.name:
        storage, name = field_file.storage, field_file.name
        transaction.on_commit(lambda: storage.delete(name))


@receiver(post_delete, sender=SubmissionFile, dispatch_uid="assignments.submission_file_cleanup")
@receiver(post_delete, sender=AssignmentAttachment, dispatch_uid="assignments.attachment_cleanup")
def file_row_deleted(sender, instance, **kwargs):
    _delete_file_on_commit(instance.file)


@receiver(course_duplicated, dispatch_uid="assignments.copy_on_duplicate")
def copy_assignments(sender, source, clone, **kwargs):
    services.copy_course_assignments(source, clone)


if services.assignment_lesson_guard not in learning.manual_completion_guards:
    learning.manual_completion_guards.append(services.assignment_lesson_guard)
