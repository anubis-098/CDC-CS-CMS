from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Claim, WmosReportRow


class IncompleteClaimTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('member')
        self.client.force_login(self.user)
        self.complete = {
            'document_date': '2026-12-15', 'status': 'open', 'department': '88', 'branch': '001',
            'reporter': 'Reporter', 'warehouse': 'CDC', 'seal_status': 'ปกติ',
            'items-TOTAL_FORMS': '1', 'items-INITIAL_FORMS': '0', 'items-0-status': 'open',
            'items-0-item_code': 'SKU', 'items-0-item_name': 'Product', 'items-0-st_claim': '0',
        }

    def create(self, **changes):
        response = self.client.post(reverse('claim_new'), {**self.complete, **changes}, follow=True)
        self.assertEqual(response.redirect_chain[0][1], 302)
        return Claim.objects.latest('pk'), response

    def test_complete_claim_keeps_chosen_status(self):
        self.assertEqual(self.create()[0].status, 'open')

    def test_each_missing_value_forces_processing(self):
        for name in ('document_date', 'status', 'department', 'branch', 'reporter', 'warehouse', 'seal_status',
                     'items-0-status', 'items-0-item_code', 'items-0-item_name', 'items-0-st_claim'):
            with self.subTest(name=name):
                claim, response = self.create(**{name: ''})
                self.assertEqual(claim.status, 'processing')
                self.assertContains(response, 'ยังขาดข้อมูลจำเป็น 1 ช่อง')
                self.assertEqual(claim.items.count(), 1)

    def test_other_reason_without_remark_is_incomplete(self):
        self.assertEqual(self.create(**{'items-0-reason': 'อื่น ๆ (โปรดระบุ)'})[0].status, 'processing')

    def test_blank_form_saves_and_every_output_renders(self):
        blank = {name: '' for name in self.complete if not name.endswith('_FORMS')}
        claim, _ = self.create(**blank, **{'items-0-shipment_no': 'SHIP'})
        self.assertIsNone(claim.document_date)
        self.assertIsNone(claim.items.get().st_claim)
        for url in (reverse('claim_list'), reverse('print_center'), reverse('claim_edit', args=[claim.pk]),
                    reverse('print_document', args=[claim.pk]), reverse('claim_export', args=[claim.pk]),
                    reverse('claim_export_excel', args=[claim.pk])):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_untouched_item_row_is_not_saved(self):
        claim, _ = self.create(**{'items-0-item_code': '', 'items-0-item_name': '', 'items-0-st_claim': ''})
        self.assertEqual((claim.status, claim.items.count()), ('processing', 0))

    def test_cancelled_claim_may_stay_incomplete(self):
        self.assertEqual(self.create(status='cancelled', reporter='')[0].status, 'cancelled')

    def test_completing_later_accepts_the_chosen_status(self):
        claim, _ = self.create(reporter='')
        item = claim.items.get()
        data = {**self.complete, 'version': claim.updated_at.isoformat(), 'status': 'review',
                'items-INITIAL_FORMS': '1', 'items-0-id': item.pk}
        self.assertEqual(self.client.post(reverse('claim_edit', args=[claim.pk]), data).status_code, 302)
        claim.refresh_from_db()
        self.assertEqual((claim.status, claim.reporter), ('review', 'Reporter'))

    def change_status(self, claim, status):
        claim.refresh_from_db()
        return self.client.post(reverse('claim_status', args=[claim.pk]), {
            'status': status, 'previous_status': claim.status, 'version': claim.updated_at.isoformat(),
        }).status_code

    def test_list_status_is_locked_until_complete(self):
        claim, _ = self.create(reporter='')
        for status in ('open', 'review', 'closed'):
            self.assertEqual(self.change_status(claim, status), 400)
        page = self.client.get(reverse('claim_list'))
        self.assertContains(page, '<option value="closed" disabled>ปิดรายการ</option>', html=True)
        self.assertContains(page, 'ยังขาดข้อมูลจำเป็น 1 ช่อง')
        self.assertEqual(self.change_status(claim, 'cancelled'), 200)
        self.assertEqual(self.change_status(claim, 'closed'), 400)
        self.assertEqual(self.change_status(claim, 'processing'), 200)

        claim.refresh_from_db()
        data = {**self.complete, 'version': claim.updated_at.isoformat(), 'status': 'processing',
                'items-INITIAL_FORMS': '1', 'items-0-id': claim.items.get().pk}
        self.assertEqual(self.client.post(reverse('claim_edit', args=[claim.pk]), data).status_code, 302)
        self.assertNotContains(self.client.get(reverse('claim_list')), 'ยังขาดข้อมูลจำเป็น')
        self.assertEqual(self.change_status(claim, 'closed'), 200)
        self.assertNotIn('missing_count', [c['field'] for entry in claim.history.all() for c in entry.changes])

    def test_unresolved_ops_type_stays_incomplete_on_resave(self):
        for ops in ('NM', 'XD'):
            WmosReportRow.objects.create(shipment='S1', po='P1', store='1', item='SKU', ops_type=ops,
                                         shipped_mu=1, shipped_cs=1, details={})
        claim, _ = self.create(**{'items-0-shipment_no': 'S1'})
        self.assertEqual((claim.status, claim.missing_count), ('processing', 1))
        data = {**self.complete, 'version': claim.updated_at.isoformat(), 'status': 'closed', 'items-0-shipment_no': 'S1',
                'items-INITIAL_FORMS': '1', 'items-0-id': claim.items.get().pk}
        self.client.post(reverse('claim_edit', args=[claim.pk]), data)
        claim.refresh_from_db()
        self.assertEqual((claim.status, claim.missing_count), ('processing', 1))

    def test_invalid_values_are_still_rejected(self):
        for name, value in (('document_date', 'bad'), ('items-0-st_claim', '-1'), ('warehouse', 'bad')):
            with self.subTest(name=name):
                self.assertEqual(self.client.post(reverse('claim_new'), {**self.complete, name: value}).status_code, 200)
        self.assertFalse(Claim.objects.exists())
