from django.db import migrations


def convert(apps, change):
    UserPreference = apps.get_model('claims', 'UserPreference')
    for preference in UserPreference.objects.exclude(color_presets=[]):
        preference.color_presets = change(preference.color_presets)
        preference.save(update_fields=['color_presets'])


def forwards(apps, schema_editor):
    convert(apps, lambda presets: list(dict.fromkeys(preset['color'] for preset in presets)))


def backwards(apps, schema_editor):
    convert(apps, lambda presets: [{'name': color, 'color': color} for color in presets])


class Migration(migrations.Migration):

    dependencies = [
        ('claims', '0015_claim_missing_count'),
    ]

    operations = [migrations.RunPython(forwards, backwards)]
