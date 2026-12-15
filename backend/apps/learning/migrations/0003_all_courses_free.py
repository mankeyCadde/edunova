"""U137: every course is free. SimulatedPurchase is removed; "simulated" enrollments become "free".

The enrollments themselves (student, course, status, progress, lesson progress, certificates) are kept
unchanged: only their access_type label changes, before the stricter check constraint is added.
The simulated-purchase rows (demo records of a list price, never revenue) are dropped with their table.
Reverse: the table comes back empty and the enrollments stay "free".
"""
from django.conf import settings
from django.db import migrations, models


def simulated_to_free(apps, schema_editor):
    Enrollment = apps.get_model("learning", "Enrollment")
    Enrollment.objects.filter(access_type="simulated").update(access_type="free")


class Migration(migrations.Migration):

    dependencies = [
        ('courses', '0006_all_courses_free'),
        ('learning', '0002_certificate_userachievement'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='enrollment',
            name='enrollment_access_type_valid',
        ),
        migrations.RunPython(simulated_to_free, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='simulatedpurchase',
            name='course',
        ),
        migrations.RemoveField(
            model_name='simulatedpurchase',
            name='enrollment',
        ),
        migrations.RemoveField(
            model_name='simulatedpurchase',
            name='student',
        ),
        migrations.AlterField(
            model_name='enrollment',
            name='access_type',
            field=models.CharField(choices=[('free', 'Free course'), ('admin_grant', 'Granted by an administrator')], max_length=12),
        ),
        migrations.AddConstraint(
            model_name='enrollment',
            constraint=models.CheckConstraint(condition=models.Q(('access_type__in', ['free', 'admin_grant'])), name='enrollment_access_type_valid'),
        ),
        migrations.DeleteModel(
            name='SimulatedPurchase',
        ),
    ]
