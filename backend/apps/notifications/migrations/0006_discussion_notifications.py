"""Remove mention alerts and identify each discussion edit/deletion separately.

Other existing alerts retain their IDs, timestamps and read state. Reversing
removes action-based alerts; deleted mention alerts cannot be restored.
"""

from django.db import migrations, models


def remove_mentions(apps, schema_editor):
    Notification = apps.get_model("notifications", "Notification")
    Notification.objects.using(schema_editor.connection.alias).filter(
        event_type="mention"
    ).delete()


def remove_action_notifications(apps, schema_editor):
    Notification = apps.get_model("notifications", "Notification")
    Notification.objects.using(schema_editor.connection.alias).filter(
        activity_id__isnull=False
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("notifications", "0005_export_link_notifications")]

    operations = [
        migrations.AddField(
            model_name="notification",
            name="activity_id",
            field=models.PositiveBigIntegerField(blank=True, editable=False, null=True),
        ),
        migrations.RemoveConstraint(
            model_name="notification", name="unique_notification_event"
        ),
        migrations.AddConstraint(
            model_name="notification",
            constraint=models.UniqueConstraint(
                fields=[
                    "recipient",
                    "actor",
                    "event_type",
                    "content_type",
                    "object_id",
                ],
                condition=models.Q(activity_id__isnull=True),
                name="unique_notification_event",
            ),
        ),
        migrations.AddConstraint(
            model_name="notification",
            constraint=models.UniqueConstraint(
                fields=["recipient", "activity_id"],
                name="unique_notification_activity",
            ),
        ),
        migrations.AlterField(
            model_name="notification",
            name="event_type",
            field=models.CharField(
                choices=[
                    ("follow", "Follow"),
                    ("like", "Post like"),
                    ("reply", "Reply"),
                    ("post_updated", "Post edited"),
                    ("post_deleted", "Post deleted"),
                    ("export_link_emailed", "Export link emailed"),
                ],
                max_length=50,
            ),
        ),
        migrations.RunPython(remove_mentions, remove_action_notifications),
    ]
