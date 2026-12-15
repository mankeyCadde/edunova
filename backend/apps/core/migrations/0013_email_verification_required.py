# Email ownership verification is required by default (U127). The settings row already exists in every
# database (0002), so the new default alone would change nothing: switch the existing row on as well.
# Administrators can still turn it off on the settings page (e.g. while email delivery is being set up).

from django.db import migrations, models


def require_verification(apps, schema_editor):
    apps.get_model("core", "PlatformSettings").objects.update(require_email_verification=True)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0012_email_verification_and_phase14_actions'),
    ]

    operations = [
        migrations.AlterField(
            model_name='platformsettings',
            name='require_email_verification',
            field=models.BooleanField(default=True, help_text='Students and instructors must confirm their email before signing in (Phase 14).'),
        ),
        # Reversing keeps the setting as it is (an owner decision, not schema).
        migrations.RunPython(require_verification, migrations.RunPython.noop),
    ]
