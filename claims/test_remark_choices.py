import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .forms import ClaimItemForm
from .models import Claim, ClaimItem

OVER = ClaimItemForm.OVER_REASON
CHOICES = ClaimItemForm.REMARK_CHOICES[OVER]


class RemarkChoiceTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser('remark'))
        self.data = {
            'document_date': '2026-12-22', 'status': 'open', 'branch': '001', 'warehouse': 'CDC Dry',
            'seal_status': 'ปกติ', 'items-TOTAL_FORMS': '1', 'items-INITIAL_FORMS': '0',
            'items-0-status': 'open', 'items-0-item_code': 'SKU', 'items-0-item_name': 'Item',
            'items-0-st_claim': '1', 'items-0-reason': OVER,
        }

    def post(self, **changes):
        return self.client.post(reverse('claim_new'), {**self.data, **changes})

    def test_over_delivery_lists_the_four_remarks(self):
        self.assertEqual(CHOICES, (
            'สินค้าเกินไม่มีโหลด สาขารับ', 'สินค้าเกินไม่มีโหลด สาขาไม่รับ',
            'สินค้าเกินจากโหลด สาขารับ', 'สินค้าเกินจากโหลด สาขาไม่รับ',
        ))
        page = self.client.get(reverse('claim_new'))
        reason = page.context['items'].forms[0]['reason']
        self.assertEqual(json.loads(reason.field.widget.attrs['data-remark-choices']), {OVER: list(CHOICES)})
        self.assertContains(page, '/static/remark-choices.')

    def test_remark_from_the_list_saves_a_complete_claim(self):
        self.assertEqual(self.post(**{'items-0-remark': CHOICES[2]}).status_code, 302)
        claim = Claim.objects.get()
        self.assertEqual((claim.status, claim.items.get().remark), ('open', CHOICES[2]))

    def test_blank_remark_keeps_the_claim_incomplete(self):
        self.assertEqual(self.post(**{'items-0-remark': ''}).status_code, 302)
        self.assertEqual(Claim.objects.get().status, 'processing')

    def test_remark_outside_the_list_is_rejected(self):
        response = self.post(**{'items-0-remark': 'พิมพ์เอง'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('เลือกหมายเหตุจากรายการ', response.context['items'].forms[0].errors['remark'])
        self.assertFalse(Claim.objects.exists())

    def test_other_reasons_keep_free_text_remarks(self):
        self.assertEqual(self.post(**{'items-0-reason': 'สินค้าส่งขาด', 'items-0-remark': 'พิมพ์เอง'}).status_code, 302)
        self.assertEqual(ClaimItem.objects.get().remark, 'พิมพ์เอง')

    def test_remark_saved_before_the_list_can_stay(self):
        user = User.objects.get()
        claim = Claim.objects.create(number='CLM-OLD', branch='001', warehouse='CDC Dry', created_by=user, updated_by=user)
        item = ClaimItem.objects.create(claim=claim, item_code='SKU', item_name='Item', st_claim=1,
                                        reason=OVER, remark='หมายเหตุเดิม')
        data = {**self.data, 'version': claim.updated_at.isoformat(), 'items-INITIAL_FORMS': '1',
                'items-0-id': item.pk, 'items-0-remark': 'หมายเหตุเดิม', 'items-0-st_claim': '2'}
        self.assertEqual(self.client.post(reverse('claim_edit', args=[claim.pk]), data).status_code, 302)
        item.refresh_from_db()
        self.assertEqual((item.remark, item.st_claim), ('หมายเหตุเดิม', 2))
        data['items-0-remark'] = 'หมายเหตุใหม่'
        claim.refresh_from_db()
        data['version'] = claim.updated_at.isoformat()
        self.assertEqual(self.client.post(reverse('claim_edit', args=[claim.pk]), data).status_code, 200)

    def test_list_page_keeps_only_export_selected(self):
        page = self.client.get(reverse('claim_list'))
        self.assertNotContains(page, 'Export Excel')
        self.assertContains(page, 'ส่งออก Excel ที่เลือก')
