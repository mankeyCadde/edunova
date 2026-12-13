"""python manage.py expire_quiz_attempts — finish every quiz attempt whose deadline has passed.

Overdue attempts are also finished lazily whenever their student opens the quiz, so this command
is optional (e.g. a cron job before computing grades). Each attempt is scored on the answers saved
before its deadline and marked "expired". Safe to run at any time and repeatedly.
"""
from django.core.management.base import BaseCommand

from apps.quizzes.services import expire_overdue


class Command(BaseCommand):
    help = "Finish quiz attempts whose time limit or closing time has passed (scored on saved answers)."

    def handle(self, *args, **options):
        count = expire_overdue()
        self.stdout.write(self.style.SUCCESS(f"Finished {count} overdue quiz attempt(s)."))
