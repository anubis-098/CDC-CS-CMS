from datetime import date, datetime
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
            number='CLM-TEST', branch='88067', branch_name='Mae Sai',
            plate='65-2138', driver='Driver', created_by=self.user,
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

    def export(self, **params):
        response = self.client.get(reverse('export_excel'), params)
        self.assertEqual(response.status_code, 200)
        return response, load_workbook(BytesIO(b''.join(response.streaming_content)))

    def test_selected_documents_export_together_with_document_sheet(self):
        other = Claim.objects.create(number='CLM-OTHER', branch='88067', created_by=self.user, updated_by=self.user)
        skipped = Claim.objects.create(number='CLM-SKIPPED', branch='88067', created_by=self.user, updated_by=self.user)
        ClaimItem.objects.create(claim=other, item_code='00108', item_name='Soap', st_claim=Decimal('1'))
        self.claim.document_date = date(2026, 12, 1)
        self.claim.warehouse = 'CDC Dry'
        self.claim.save()
        response, book = self.export(id=[self.claim.pk, other.pk, 'x', '²'])
        self.assertIn('cdc-claims-selected.xlsx', response['Content-Disposition'])
        report = book['Night Run Complete']
        self.assertEqual({report.cell(row, 2).value for row in range(6, report.max_row + 1)}, {'CLM-TEST', 'CLM-OTHER'})
        documents = book['ข้อมูลเอกสาร']
        header = [cell.value for cell in documents[1]]
        self.assertEqual(header[:3], ['เลขที่เอกสาร', 'วันที่เอกสาร', 'สถานะเอกสาร'])
        rows = {row[0]: dict(zip(header, row)) for row in documents.iter_rows(min_row=2, values_only=True)}
        self.assertEqual(set(rows), {'CLM-TEST', 'CLM-OTHER'})
        self.assertNotIn(skipped.number, rows)
        self.assertEqual(rows['CLM-TEST']['วันที่เอกสาร'], datetime(2026, 12, 1))
        self.assertEqual(rows['CLM-TEST']['คลังสินค้า'], 'CDC Dry 890')
        self.assertEqual(rows['CLM-TEST']['ผู้สร้างเอกสาร'], 'officer')
        self.assertEqual(rows['CLM-OTHER']['จำนวนรายการสินค้า'], 1)
        self.assertEqual(documents.auto_filter.ref, f'A1:{documents.cell(1, len(header)).column_letter}3')

    def test_export_without_selection_keeps_filtered_list(self):
        Claim.objects.create(number='CLM-OTHER', branch='1', created_by=self.user, updated_by=self.user)
        _, book = self.export(q='CLM-TEST')
        rows = [row[0] for row in book['ข้อมูลเอกสาร'].iter_rows(min_row=2, values_only=True)]
        self.assertEqual(rows, ['CLM-TEST'])

    def test_list_has_selection_checkboxes_for_export(self):
        page = self.client.get(reverse('claim_list'))
        self.assertContains(page, 'id="claim-export-form"')
        self.assertContains(page, f'<input type="checkbox" name="id" value="{self.claim.pk}" form="claim-export-form" aria-label="เลือก CLM-TEST">', html=True)
        self.assertContains(page, 'class="select-all"')
