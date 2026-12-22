from django.contrib.auth.models import Permission, User
from django.test import Client, TestCase
from django.urls import reverse

from .document_numbers import next_document_number
from .models import Claim, ClaimHistory, ClaimItem


class ClaimDeleteTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('delete-admin')
        self.client.force_login(self.admin)

    def claim(self, number):
        claim = Claim.objects.create(number=number, branch='001', warehouse='CDC Dry',
                                     created_by=self.admin, updated_by=self.admin)
        ClaimItem.objects.create(claim=claim, item_code='SKU', item_name='Item', st_claim=1)
        ClaimHistory.objects.create(claim=claim, user=self.admin, action='create', changes=[])
        return claim

    def delete(self, claim, **data):
        return self.client.post(reverse('claim_delete', args=[claim.pk]), data)

    def test_delete_removes_claim_items_and_history(self):
        claim = self.claim('CLM-202612-D001')
        response = self.delete(claim, next='/claims/?q=CLM&page=2')
        self.assertRedirects(response, '/claims/?q=CLM&page=2', fetch_redirect_response=False)
        self.assertFalse(Claim.objects.exists())
        self.assertFalse(ClaimItem.objects.exists())
        self.assertFalse(ClaimHistory.objects.exists())
        self.assertContains(self.client.get(reverse('claim_list')), 'ลบเอกสาร CLM-202612-D001 แล้ว')

    def test_unsafe_next_goes_back_to_list(self):
        response = self.delete(self.claim('CLM-202612-D001'), next='https://example.com/')
        self.assertRedirects(response, reverse('claim_list'), fetch_redirect_response=False)

    def test_deleted_latest_number_is_given_out_again(self):
        for serial in (1, 2, 3):
            self.claim(f'CLM-202612-D00{serial}')
        self.assertEqual(next_document_number('CLM-202612-D'), 'CLM-202612-D004')
        self.delete(Claim.objects.get(number='CLM-202612-D003'))
        self.assertEqual(next_document_number('CLM-202612-D'), 'CLM-202612-D003')

    def test_deleted_middle_number_can_be_used_again(self):
        for serial in (1, 2, 3):
            self.claim(f'CLM-202612-D00{serial}')
        self.delete(Claim.objects.get(number='CLM-202612-D002'))
        # Automatic numbering continues after the latest number.
        self.assertEqual(next_document_number('CLM-202612-D'), 'CLM-202612-D004')
        lookup = self.client.post(reverse('document_reservation'), {'number': 'CLM-202612-D002', 'action': 'check'})
        self.assertEqual(lookup.json()['state'], 'reserved')
        response = self.client.post(reverse('claim_new'), {
            'document_number': 'CLM-202612-D002', 'document_date': '2026-12-22', 'status': 'open',
            'branch': '001', 'warehouse': 'CDC Dry', 'seal_status': 'ปกติ',
            'items-TOTAL_FORMS': '1', 'items-INITIAL_FORMS': '0', 'items-0-status': 'open',
            'items-0-item_code': 'SKU', 'items-0-item_name': 'Item', 'items-0-st_claim': '1',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Claim.objects.filter(number='CLM-202612-D002').exists())

    def test_only_accounts_with_delete_permission_can_delete(self):
        claim = self.claim('CLM-202612-D001')
        self.assertEqual(self.client.get(reverse('claim_delete', args=[claim.pk])).status_code, 405)
        editor = User.objects.create_user('delete-editor')
        editor.user_permissions.add(*Permission.objects.filter(codename__in=['view_claim', 'change_claim']))
        self.client.force_login(editor)
        self.assertEqual(self.delete(claim).status_code, 403)
        self.assertNotContains(self.client.get(reverse('claim_list')), 'delete-claim-form')
        self.client.logout()
        self.assertEqual(self.delete(claim).status_code, 302)
        self.assertTrue(Claim.objects.filter(pk=claim.pk).exists())

    def test_list_shows_delete_button_and_csrf_is_required(self):
        claim = self.claim('CLM-202612-D001')
        page = self.client.get(reverse('claim_list'))
        self.assertContains(page, f'action="{reverse("claim_delete", args=[claim.pk])}"')
        self.assertContains(page, 'aria-label="ลบเอกสาร CLM-202612-D001"')
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(reverse('claim_delete', args=[claim.pk])).status_code, 403)
        self.assertEqual(self.delete(Claim(pk=999999)).status_code, 404)
