"""Deliver scheduled announcements whose time has come (notifications + optional emails), once each.

Pages also trigger this when they load notifications, so the command only makes delivery timely when
nobody is online. Example cron: */5 * * * *  ... manage.py publish_announcements
"""
from django.core.management.base import BaseCommand

from apps.communication import services


class Command(BaseCommand):
    help = "Deliver due scheduled announcements (idempotent)."

    def handle(self, *args, **options):
        n = services.deliver_due_announcements(background_email=False)
        self.stdout.write(f"Scheduled announcements delivered: {n}.")
