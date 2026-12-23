from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0008_signup_plans'),
    ]

    operations = [
        migrations.DeleteModel(
            name='Refusal',
        ),
    ]
