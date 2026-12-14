from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Claim, ClaimHistory, ClaimItem


class ClaimHistoryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('historian')
        self.client.force_login(self.user)
        self.claim = Claim.objects.create(
            department='88', branch='001', reporter='Reporter', warehouse='CDC',
            created_by=self.user, updated_by=self.user,
        )
        self.item = ClaimItem.objects.create(
            claim=self.claim, item_code='SKU-1', item_name='Product', st_claim=Decimal('1.000'),
        )

    def payload(self, **changes):
        data = {
            'version': self.claim.updated_at.isoformat(), 'interactive_number': '1',
            'document_date': self.claim.document_date.isoformat(), 'status': 'open',
            'department': '88', 'branch': '001', 'reporter': 'Reporter', 'warehouse': 'CDC',
            'seal_status': 'ปกติ', 'items-TOTAL_FORMS': '1', 'items-INITIAL_FORMS': '1',
            'items-0-id': str(self.item.pk), 'items-0-claim': str(self.claim.pk),
            'items-0-status': 'open', 'items-0-item_code': 'SKU-1', 'items-0-item_name': 'Product',
            'items-0-st_claim': '1',
        }
        data.update(changes)
        return data

    def test_edit_records_claim_and_item_changes(self):
        response = self.client.post(reverse('claim_edit', args=[self.claim.pk]), self.payload(**{
            'reporter': 'New reporter', 'items-0-st_claim': '2.5',
        }))
        self.assertRedirects(response, reverse('claim_edit', args=[self.claim.pk]))
        entry = ClaimHistory.objects.get()
        self.assertEqual((entry.action, entry.user), ('update', self.user))
        changes = {(change['item'], change['field']): (change['old'], change['new']) for change in entry.changes}
        self.assertEqual(changes, {
            ('', 'reporter'): ('Reporter', 'New reporter'),
            ('SKU-1', 'st_claim'): ('1', '2.5'),
        })
        page = self.client.get(reverse('claim_edit', args=[self.claim.pk]))
        self.assertContains(page, 'ประวัติการแก้ไข')
        self.assertContains(page, 'New reporter')

    def test_unchanged_save_records_nothing(self):
        self.client.post(reverse('claim_edit', args=[self.claim.pk]), self.payload())
        self.assertFalse(ClaimHistory.objects.exists())

    def test_create_and_status_change_are_recorded(self):
        response = self.client.post(reverse('claim_new'), {
            'document_number': '', 'document_date': '2026-11-24', 'status': 'open', 'department': '88',
            'branch': '001', 'reporter': 'Reporter', 'warehouse': 'CDC', 'seal_status': 'ปกติ',
            'items-TOTAL_FORMS': '1', 'items-INITIAL_FORMS': '0', 'items-0-status': 'open',
            'items-0-item_code': 'SKU-9', 'items-0-item_name': 'Product', 'items-0-st_claim': '1',
        })
        self.assertEqual(response.status_code, 302)
        claim = Claim.objects.exclude(pk=self.claim.pk).get()
        self.assertEqual(list(claim.history.values_list('action', flat=True)), ['create'])
        self.client.post(reverse('claim_status', args=[claim.pk]), {
            'status': 'review', 'previous_status': 'open', 'version': claim.updated_at.isoformat(),
        })
        latest = claim.history.first()
        self.assertEqual(latest.action, 'status')
        self.assertEqual(latest.changes[0]['old'], 'เปิดรายการ')
        self.assertEqual(latest.changes[0]['new'], 'รอตรวจสอบ')
