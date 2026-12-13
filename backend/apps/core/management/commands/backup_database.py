"""python manage.py backup_database — same backup as "Back up now" on the settings page (cron-ready)."""
from django.core.management.base import BaseCommand, CommandError

from apps.core import services_backup
from apps.core.audit import audit
from apps.core.models import AuditLog


class Command(BaseCommand):
    help = "Copy the SQLite database into BACKUP_DIR (online backup + integrity check; keeps the newest BACKUP_KEEP)."

    def handle(self, *args, **options):
        try:
            backup = services_backup.create_backup()
        except services_backup.BackupUnavailable as exc:
            raise CommandError(str(exc)) from exc
        audit(AuditLog.Action.BACKUP_CREATED, metadata={"name": backup["name"], "size": backup["size"], "source": "command"})
        self.stdout.write(f"Backup created: {backup['name']} ({backup['size']} bytes) in {services_backup.backup_dir()}")
