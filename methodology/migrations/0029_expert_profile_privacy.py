"""Privacy preference columns on ExpertProfile."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("methodology", "0028_agent_interaction"),
    ]

    operations = [
        migrations.AddField(
            model_name="expertprofile",
            name="show_on_experts",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="expertprofile",
            name="share_email",
            field=models.BooleanField(default=True),
        ),
    ]