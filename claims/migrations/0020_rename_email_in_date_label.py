from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('claims', '0019_wmos_upload_history'),
    ]

    operations = [
        migrations.AlterField(
            model_name='claim',
            name='paper_date',
            field=models.DateField(blank=True, null=True, verbose_name='E-mail in Date'),
        ),
    ]
