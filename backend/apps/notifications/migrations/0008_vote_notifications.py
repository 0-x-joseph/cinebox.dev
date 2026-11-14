"""Rename likes to upvotes, merging duplicates without resetting read state.

Duplicate pairs retain the oldest alert's ID and timestamp. Reversing removes
downvote alerts; removed duplicates and downvote alerts cannot be restored.
"""

from django.db import migrations


def rename_votes(apps, schema_editor, old_type, new_type):
    Notification = apps.get_model("notifications", "Notification")
    rows = Notification.objects.using(schema_editor.connection.alias)
    for alert in rows.filter(event_type=old_type).order_by("pk").iterator():
        duplicate = rows.filter(
            recipient_id=alert.recipient_id,
            actor_id=alert.actor_id,
            content_type_id=alert.content_type_id,
            object_id=alert.object_id,
            event_type=new_type,
        ).first()
        if duplicate is None:
            rows.filter(pk=alert.pk).update(event_type=new_type)
            continue
        keep, remove = sorted(
            (alert, duplicate), key=lambda row: (row.timestamp, row.pk)
        )
        rows.filter(pk=remove.pk).delete()
        rows.filter(pk=keep.pk).update(
            event_type=new_type, read=keep.read or remove.read
        )


def forwards(apps, schema_editor):
    rename_votes(apps, schema_editor, "like", "upvote")


def backwards(apps, schema_editor):
    Notification = apps.get_model("notifications", "Notification")
    Notification.objects.using(schema_editor.connection.alias).filter(
        event_type="downvote"
    ).delete()
    rename_votes(apps, schema_editor, "upvote", "like")


class Migration(migrations.Migration):
    dependencies = [("notifications", "0007_alter_notification_event_type")]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
