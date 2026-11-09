from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("chat", "0002_initial")]

    operations = [
        migrations.AddIndex(
            model_name="message",
            index=models.Index(
                fields=["conversation", "-id"], name="chat_msg_conv_id_idx"
            ),
        ),
    ]
