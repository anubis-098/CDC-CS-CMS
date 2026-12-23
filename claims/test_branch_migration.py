from importlib import import_module

from django.apps import apps
from django.contrib.auth.models import User
from django.test import TestCase

from .models import Claim, StoreMaster

migration = import_module('claims.migrations.0021_branch_store_number')


class BranchStoreNumberMigrationTests(TestCase):
    def test_store_codes_become_store_numbers(self):
        user = User.objects.create_user('migration')
        StoreMaster.objects.create(number='56', code='88056', name='Store')
        StoreMaster.objects.create(number='Hub URT', code='HUB1', name='Hub')
        cases = {'88056': '056', '56': '056', '0056': '056', '056': '056', 'hub1': 'Hub URT', '99999': '99999', '': ''}
        claims = {branch: Claim.objects.create(number=f'CLM-{index}', branch=branch, branch_name='Saved name',
                                               created_by=user, updated_by=user)
                  for index, branch in enumerate(cases)}
        for _ in range(2):  # Running it again changes nothing more.
            migration.use_store_numbers(apps, None)
            for before, after in cases.items():
                with self.subTest(before=before):
                    saved = Claim.objects.get(pk=claims[before].pk)
                    self.assertEqual((saved.branch, saved.branch_name), (after, 'Saved name'))
                    self.assertEqual(saved.updated_at, claims[before].updated_at)
