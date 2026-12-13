"""Daily: remind students of assignments they still have to submit (3 days and 1 day before the deadline).

Safe to run more often or twice: each reminder is sent once (per assignment, student, deadline and window).
Example cron (platform time zone does not matter, the command counts days in it):
    15 6 * * *  cd /srv/edunova/backend && .venv/bin/python manage.py send_deadline_reminders
"""
from django.core.management.base import BaseCommand

from apps.communication import services


class Command(BaseCommand):
    help = "Send assignment deadline reminders (idempotent; schedule daily)."

    def add_arguments(self, parser):
        parser.add_argument("--no-email", action="store_true", help="Create in-app notifications only.")

    def handle(self, *args, **options):
        counts = services.send_deadline_reminders(send_email=not options["no_email"])
        self.stdout.write(f"Deadline reminders: {counts['notified']} sent, {counts['emailed']} emailed "
                          f"({counts['checked']} student-assignment pairs checked).")
