from decimal import Decimal
from django.contrib.auth.models import User
from django.test import TestCase
from .forms import ItemFormSet
from .models import Claim, ClaimItem


class ClaimTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('tester', password='test-only-password')
        self.claim = Claim.objects.create(branch='001', driver='Tester', warehouse='CDC Dry', created_by=self.user, updated_by=self.user)
        ClaimItem.objects.create(claim=self.claim, item_code='SKU-1', item_name='=SUM(1,2)', load=Decimal('12.000'), wmos_shipped_mu=Decimal('10.125'), st_claim=Decimal('2.010'))

    def test_login_required(self):
        self.assertEqual(self.client.get('/claims/').status_code, 302)

    def test_permission_required(self):
        user = User.objects.create_user('viewer', password='test-only-password')
        self.client.force_login(user)
        self.assertEqual(self.client.get('/claims/').status_code, 403)

    def test_diff_uses_decimal(self):
        self.assertEqual(self.claim.items.get().diff, Decimal('8.115'))

    def test_pages_render(self):
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get('/'), '/claims/')
        for path in ['/claims/', '/claims/new/', f'/claims/{self.claim.pk}/']:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_csv_escapes_formula(self):
        self.client.force_login(self.user)
        response = self.client.get('/claims/export/')
        self.assertEqual(response.status_code, 200)
        self.assertIn("'=SUM(1,2)", response.content.decode('utf-8-sig'))

    def test_claim_without_items_is_incomplete(self):
        formset = ItemFormSet({'items-TOTAL_FORMS': '0', 'items-INITIAL_FORMS': '0'}, instance=Claim(), prefix='items')
        self.assertTrue(formset.is_valid())
        self.assertEqual(formset.missing_count(), 1)

    def test_invalid_post_does_not_create_claim(self):
        self.client.force_login(self.user)
        response = self.client.post('/claims/new/', {'branch': '001'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Claim.objects.count(), 1)

    def test_item_limit_counts_only_items_kept(self):
        empty_claim = Claim.objects.create(
            branch='001', driver='Tester', warehouse='CDC Dry',
            created_by=self.user, updated_by=self.user,
        )
        payload = {'items-TOTAL_FORMS': '16', 'items-INITIAL_FORMS': '0'}
        for index in range(16):
            for name, value in {
                'status': 'open', 'item_code': f'SKU-{index}', 'item_name': 'Product',
                'load': '1', 'st_claim': '0', 'reason': 'สินค้าส่งขาด',
            }.items():
                payload[f'items-{index}-{name}'] = value
        formset = ItemFormSet(payload, instance=empty_claim, prefix='items')
        self.assertFalse(formset.is_valid())
        self.assertEqual(formset.non_form_errors().as_data()[0].code, 'too_many_forms')
        payload['items-15-DELETE'] = 'on'
        self.assertFalse(ItemFormSet(payload, instance=self.claim, prefix='items').is_valid())
        formset = ItemFormSet(payload, instance=empty_claim, prefix='items')
        self.assertTrue(formset.is_valid(), formset.errors)
        self.assertEqual(formset.empty_form.fields['shipment_no'].label, 'Shipment ID')
        self.assertTrue(formset.empty_form.fields['wmos_shipped_mu'].disabled)
        names = list(formset.empty_form.fields)
        position = names.index('item_name')
        self.assertEqual(names[position:position + 3], ['item_name', 'lot', 'seal_number'])
        for name in ('lot', 'seal_number'):
            self.assertTrue(formset.empty_form.fields[name].disabled)
        for name in ('status', 'wmos_ops_type', 'load', 'load_no', 'wmos_last_updated', 'wmos_shipped_cs'):
            self.assertNotIn(name, formset.empty_form.fields)
        self.assertEqual(formset.save()[0].reason, 'สินค้าส่งขาด')

    def test_print_and_export_require_permission(self):
        user = User.objects.create_user('no-print-access')
        self.client.force_login(user)
        for path in ['/claims/print/', f'/claims/{self.claim.pk}/print/', f'/claims/{self.claim.pk}/export/']:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 403)

    def test_print_document_shows_saved_data(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get('/claims/print/'), self.claim.number)
        response = self.client.get(f'/claims/{self.claim.pk}/print/')
        self.assertContains(response, self.claim.number)
        self.assertContains(response, 'SKU-1')
        self.assertContains(response, 'id="print"')
        self.assertContains(response, '<tr><td>1</td>')
        self.assertNotContains(response, '# / สถานะ')

    def test_selected_csv_excludes_other_claims(self):
        other = Claim.objects.create(branch='002', driver='Other', warehouse='CDC Dry', created_by=self.user, updated_by=self.user)
        ClaimItem.objects.create(claim=other, item_code='OTHER-SKU', item_name='Other', load=1, st_claim=0)
        self.client.force_login(self.user)
        response = self.client.get(f'/claims/{self.claim.pk}/export/')
        self.assertContains(response, 'SKU-1')
        self.assertNotContains(response, 'OTHER-SKU')
        self.assertContains(response, "'=SUM(1,2)")

    def test_missing_print_document_returns_404(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get('/claims/999999/print/').status_code, 404)
        self.assertEqual(self.client.get('/claims/999999/export/').status_code, 404)
