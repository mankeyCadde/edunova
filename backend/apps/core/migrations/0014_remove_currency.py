# U137: every course is free, so the platform currency setting is removed (no prices are shown anywhere).

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0013_email_verification_required'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='platformsettings',
            name='currency',
        ),
    ]
