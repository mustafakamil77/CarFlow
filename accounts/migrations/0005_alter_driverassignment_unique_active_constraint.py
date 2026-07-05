from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0004_department"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="driverassignment",
            name="unique_active_assignment",
        ),
        migrations.AddConstraint(
            model_name="driverassignment",
            constraint=models.UniqueConstraint(
                fields=("driver", "car"),
                condition=Q(active=True),
                name="unique_active_assignment",
            ),
        ),
    ]
