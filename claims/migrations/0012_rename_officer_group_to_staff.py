from django.conf import settings
from django.db import migrations


def rename_group(apps, old_name, new_name):
    Group = apps.get_model('auth', 'Group')
    old = Group.objects.filter(name=old_name).first()
    if old is None:
        return
    new = Group.objects.filter(name=new_name).first()
    if new is None:
        old.name = new_name
        old.save(update_fields=['name'])
        return
    # Both groups exist: keep every member and permission, then drop the old one.
    new.user_set.add(*old.user_set.all())
    new.permissions.add(*old.permissions.all())
    old.delete()


def forwards(apps, schema_editor):
    rename_group(apps, 'CDC Officer', 'CDC Staff')


def backwards(apps, schema_editor):
    rename_group(apps, 'CDC Staff', 'CDC Officer')


class Migration(migrations.Migration):

    dependencies = [
        ('claims', '0011_claim_history_and_master_data_permission'),
        ('auth', '0012_alter_user_first_name_max_length'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [migrations.RunPython(forwards, backwards)]
