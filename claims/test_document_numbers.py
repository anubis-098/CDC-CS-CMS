from django.contrib.auth.models import User, Permission
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from .models import Claim, ClaimItem, DocumentReservation


class DocumentNumberTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('number-admin', password='Test-Password-951!')
        self.client.force_login(self.admin)
        self.data = {
            'document_number': 'CLM-202611-D10', 'document_date': '2026-11-10', 'status': 'open',
            'department': '88', 'department_name': 'Warehouse', 'branch': '001',
            'reporter': 'Reporter', 'warehouse': 'CDC', 'seal_status': 'ปกติ',
            'items-TOTAL_FORMS': '1', 'items-INITIAL_FORMS': '0',
            'items-0-status': 'open', 'items-0-item_code': 'SKU-1', 'items-0-item_name': 'Product',
            'items-0-load': '10', 'items-0-st_claim': '1',
        }

    def test_create_lookup_and_update_preserves_document_identity(self):
        self.assertEqual(self.client.post(reverse('claim_new'), self.data).status_code, 302)
        claim = Claim.objects.get(number=self.data['document_number'])
        old_created, old_updated = claim.created_at, claim.updated_at
        item = claim.items.get()
        lookup = self.client.get(reverse('find_document'), {'number': claim.number})
        self.assertEqual(lookup.json(), {'found': True, 'url': reverse('claim_edit', args=[claim.pk])})
        loaded = self.client.get(lookup.json()['url'])
        self.assertEqual(loaded.context['form']['department_name'].value(), 'Warehouse')
        self.assertEqual(loaded.context['items'].forms[0]['item_code'].value(), 'SKU-1')
        data = {**self.data, 'version': claim.updated_at.isoformat(), 'department_name': 'Updated', 'items-INITIAL_FORMS': '1', 'items-0-id': str(item.pk), 'items-0-st_claim': '20'}
        self.assertEqual(self.client.post(lookup.json()['url'], data).status_code, 302)
        claim.refresh_from_db()
        self.assertEqual(Claim.objects.count(), 1)
        self.assertEqual(ClaimItem.objects.count(), 1)
        self.assertEqual(claim.created_at, old_created)
        self.assertGreater(claim.updated_at, old_updated)
        self.assertEqual(claim.department_name, 'Updated')
        self.assertEqual(claim.items.get().st_claim, 20)
        printed = self.client.get(reverse('print_document', args=[claim.pk]))
        self.assertContains(printed, 'แก้ไขล่าสุด')
        self.assertEqual(printed.context['claim'].updated_at, claim.updated_at)

    def test_duplicate_new_post_loads_existing_without_replacing_items(self):
        self.client.post(reverse('claim_new'), self.data)
        claim = Claim.objects.get()
        response = self.client.post(reverse('claim_new'), {**self.data, 'reporter': 'Unexpected'})
        self.assertRedirects(response, reverse('claim_edit', args=[claim.pk]))
        claim.refresh_from_db()
        self.assertEqual(claim.reporter, 'Reporter')
        self.assertEqual(Claim.objects.count(), 1)
        self.assertEqual(ClaimItem.objects.count(), 1)

    def test_new_form_prefills_editable_prefix_and_saves_custom_suffix(self):
        url = reverse('claim_new')
        field = self.client.get(url).context['form']['document_number']
        number = field.value()
        self.assertEqual(number, f'CLM-{timezone.localdate():%Y%m}-D')
        self.assertFalse(field.field.disabled)
        self.assertFalse(Claim.objects.exists())
        self.assertEqual(self.client.post(url, {**self.data, 'document_number': number + '1'}).status_code, 302)
        self.assertEqual(Claim.objects.get().number, number + '1')

    def test_prefix_only_generates_unique_suffixes(self):
        url = reverse('claim_new')
        prefix = self.client.get(url).context['form']['document_number'].value()
        for _ in range(2):
            self.assertEqual(self.client.post(url, {**self.data, 'document_number': prefix}).status_code, 302)
        self.assertSetEqual(set(Claim.objects.values_list('number', flat=True)), {prefix + '1', prefix + '2'})
        fresh = prefix[:-1] + 'F'
        self.assertEqual(self.client.post(url, {**self.data, 'document_number': fresh}).status_code, 302)
        self.assertTrue(Claim.objects.filter(number=fresh + '1').exists())

    def test_blank_number_is_generated(self):
        self.assertEqual(self.client.post(reverse('claim_new'), {**self.data, 'document_number': ''}).status_code, 302)
        self.assertTrue(Claim.objects.get().number.startswith('CLM-'))

    def test_reservation_is_exclusive_across_sessions_and_blocks_submit(self):
        other = Client()
        other.force_login(self.admin)
        reservation = reverse('document_reservation')
        number = self.data['document_number']
        self.assertEqual(self.client.post(reservation, {'number': number}).json()['state'], 'reserved')
        self.assertEqual(other.post(reservation, {'number': number}).status_code, 409)
        self.assertEqual(other.post(reverse('claim_new'), self.data).status_code, 409)
        self.assertFalse(Claim.objects.exists())
        other.post(reservation, {'number': number, 'action': 'release'})
        self.assertEqual(other.post(reservation, {'number': number}).status_code, 409)
        self.assertEqual(self.client.post(reverse('claim_new'), self.data).status_code, 302)
        claim = Claim.objects.get()
        self.assertEqual(other.post(reservation, {'number': number}).json(), {
            'state': 'exists', 'url': reverse('claim_edit', args=[claim.pk]),
        })
        self.assertEqual(self.client.post(reservation, {'number': number, 'claim': claim.pk}).json()['state'], 'reserved')
        self.assertEqual(other.post(reservation, {'number': number, 'claim': claim.pk}).status_code, 409)
        self.assertEqual(other.post(reverse('claim_edit', args=[claim.pk]), {
            **self.data, 'version': claim.updated_at.isoformat(),
        }).status_code, 409)
        DocumentReservation.objects.update(expires_at=timezone.now())
        self.assertEqual(other.post(reservation, {'number': number, 'claim': claim.pk}).json()['state'], 'reserved')

    def test_automatic_number_skips_a_reserved_manual_number(self):
        url = reverse('claim_new')
        prefix = self.client.get(url).context['form']['document_number'].value()
        self.client.post(reverse('document_reservation'), {'number': prefix + '1'})
        other = Client()
        other.force_login(self.admin)
        self.assertEqual(other.post(url, {**self.data, 'document_number': prefix}).status_code, 302)
        self.assertEqual(Claim.objects.get().number, prefix + '2')

    def test_add_only_user_cannot_load_or_overwrite_existing(self):
        self.client.post(reverse('claim_new'), self.data)
        user = User.objects.create_user('creator')
        user.user_permissions.add(Permission.objects.get(codename='add_claim'))
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('find_document'), {'number': self.data['document_number']}).status_code, 403)
        self.assertEqual(self.client.post(reverse('claim_new'), self.data).status_code, 403)
