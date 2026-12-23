from django.db import migrations


def store_number(value):
    return value.lstrip('0') or '0' if value.isascii() and value.isdecimal() else value


def use_store_numbers(apps, schema_editor):
    """Replace saved store codes with the Store No.; branches not in the store master stay as they are."""
    Claim = apps.get_model('claims', 'Claim')
    codes, numbers = {}, {}
    for code, number in apps.get_model('claims', 'StoreMaster').objects.values_list('code', 'number'):
        codes[code.lower()] = numbers[number] = number.zfill(3)
    for branch in list(Claim.objects.order_by().values_list('branch', flat=True).distinct()):
        new = codes.get(branch.lower()) or numbers.get(store_number(branch))
        if new and new != branch:
            # update() leaves updated_at alone, so forms that are already open can still be saved.
            Claim.objects.filter(branch=branch).update(branch=new)


class Migration(migrations.Migration):
    dependencies = [('claims', '0020_rename_email_in_date_label')]

    # Going back keeps the Store No.; the application accepts both forms.
    operations = [migrations.RunPython(use_store_numbers, migrations.RunPython.noop)]
