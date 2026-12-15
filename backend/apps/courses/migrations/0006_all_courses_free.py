"""U137: every course is free. Course.price is removed.

Data step first: open course revisions (draft / pending / rejected) that propose a price change lose that
entry, so approving them later never touches a field that no longer exists. Decided revisions are history
and are left as they are (the revision code ignores a "price" entry anyway). Reverse: the column comes
back with price 0 for every course (all free), the open revisions stay without a price.
"""
from django.db import migrations

OPEN = ("draft", "pending", "rejected")


def drop_price_from_open_revisions(apps, schema_editor):
    CourseRevision = apps.get_model("courses", "CourseRevision")
    for rev in CourseRevision.objects.filter(status__in=OPEN):
        changed = False
        for blob in (rev.changes, rev.base):
            if isinstance(blob, dict) and isinstance(blob.get("course"), dict) and "price" in blob["course"]:
                del blob["course"]["price"]
                changed = True
        if changed:
            rev.save(update_fields=["changes", "base"])


class Migration(migrations.Migration):

    dependencies = [
        ('courses', '0005_coursereview'),
    ]

    operations = [
        migrations.RunPython(drop_price_from_open_revisions, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name='course',
            name='course_price_range',
        ),
        migrations.RemoveField(
            model_name='course',
            name='price',
        ),
    ]
