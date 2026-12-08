from datetime import datetime
from decimal import Decimal
from io import BytesIO

from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from .excel_export import REPORT_CONTENT_TYPE
from .models import Claim, ClaimItem, ProductMaster, StoreMaster


class ExcelExportTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('officer')
        self.user.user_permissions.add(Permission.objects.get(codename='view_claim'))
        self.client.force_login(self.user)
        self.claim = Claim.objects.create(
            number='CLM-TEST', department='CDC', branch='88067', branch_name='Mae Sai',
            reporter='Reporter', plate='65-2138', driver='Driver', created_by=self.user,
            updated_by=self.user,
        )
        StoreMaster.objects.create(number='67', code='88067', name='Mae Sai')
        ProductMaster.objects.create(code='00108', name='Soap', category='2 - Non-Food',
                                     supplier_code='095379', gtin_type='GTIN')

    def test_document_export_uses_template_and_saved_item_values(self):
        for code in ('00108', '00109'):
            ClaimItem.objects.create(
                claim=self.claim, item_code=code, item_name='Soap', shipment_no='008901',
                wmos_last_updated=timezone.make_aware(datetime(2026, 10, 20, 1)),
                wmos_shipped_mu=Decimal('40.000'), st_claim=Decimal('8.000'),
                wmos_details={'Seal Number': ['CLR000067']}, remark='=1+2',
            )
        response = self.client.get(reverse('claim_export_excel', args=[self.claim.pk]))
        self.assertEqual(response['Content-Type'], REPORT_CONTENT_TYPE)
        self.assertIn('CLM-TEST.xlsx', response['Content-Disposition'])
        book = load_workbook(BytesIO(b''.join(response.streaming_content)))
        sheet = book['Night Run Complete']
        self.assertEqual(sheet['G4'].value, 'RMS')
        self.assertEqual(sheet['B5'].value, 'Running Claim No.')
        self.assertEqual(sheet.max_column, 32)
        self.assertEqual(sheet.auto_filter.ref, 'A5:AF7')
        self.assertEqual(sheet['A6'].value, datetime(2026, 10, 20))
        self.assertEqual(sheet['C6'].value, '67')
        self.assertEqual(sheet['J6'].value, '095379')
        self.assertEqual(sheet['L7'].value, '00109')
        self.assertEqual(sheet['N6'].value, 'CLR000067')
        self.assertEqual(sheet['O6'].value, 40)
        self.assertEqual(sheet['P6'].value, 32)
        self.assertIsNone(sheet['R6'].value)
        self.assertEqual(sheet['U6'].value, 'GTIN')
        self.assertEqual(sheet['W6'].value, '=1+2')
        self.assertEqual(sheet['W6'].data_type, 's')
        self.assertEqual(sheet['O6'].style_id, sheet['O7'].style_id)
        page = self.client.get(reverse('print_document', args=[self.claim.pk]))
        self.assertContains(page, reverse('claim_export_excel', args=[self.claim.pk]))
        self.assertContains(page, 'Export Excel')
        self.assertNotContains(page, 'Export CSV')

    def test_list_export_preserves_filters_and_view_permission(self):
        url = reverse('export_excel')
        response = self.client.get(url, {'q': 'not found'})
        book = load_workbook(BytesIO(b''.join(response.streaming_content)))
        self.assertEqual(book.active.auto_filter.ref, 'A5:AF5')
        self.assertIsNone(book.active['B6'].value)
        self.client.force_login(User.objects.create_user('no-view'))
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_view_only_list_links_to_read_only_document(self):
        response = self.client.get(reverse('claim_list'))
        document = reverse('print_document', args=[self.claim.pk])
        self.assertContains(response, f'href="{document}"', count=2)
        self.assertNotContains(response, f'href="{reverse("claim_edit", args=[self.claim.pk])}"')
        self.assertNotContains(response, f'href="{reverse("claim_new")}"')
        self.assertEqual(self.client.get(document).status_code, 200)
