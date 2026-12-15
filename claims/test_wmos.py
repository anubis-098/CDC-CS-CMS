from datetime import datetime
import re
from io import BytesIO
from zipfile import ZipFile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from .forms import ClaimItemForm
from .models import ClaimItem, ProductMaster, StoreMaster, WmosImport, WmosReportRow


class WmosReportTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('wmos')
        self.client.force_login(self.user)
        StoreMaster.objects.create(number='126', code='88126', name='Store master')
        ProductMaster.objects.create(code='919757', name='Product master', supplier='Supplier master')

    def upload(self, conflicting=False, invalid=False, wrong_dimension=False):
        book = Workbook()
        sheet = book.active
        sheet.title = 'Manifest summary'
        sheet.append([
            'Shipment ID', 'POT No.', 'Last Updated', 'Store No.', 'Store Name', 'Item',
            'Description', 'Sup Code', 'Sup Name', 'Shipped QTY\n(MU)', 'Shipped QTY\n(CS)', 'OPS TYPE', 'LPN',
        ])
        for index in range(2):
            sheet.append([
                '890159068', '7000141687' if conflicting and index else '7000141686',
                '21-11-2026 00:03', '0126', 'Store export', '919757' if not invalid or not index else '',
                'Product export', '95734', 'Supplier export', '9', '10', 'XD', f'LP{index}',
            ])
        buffer = BytesIO()
        book.save(buffer)
        if wrong_dimension:
            buffer = self.with_wrong_dimension(buffer)
        response = self.client.post(reverse('wmos_upload'), {
            'report': SimpleUploadedFile('manifest.xlsx', buffer.getvalue()),
        })
        self.assertRedirects(response, reverse('master_data'))

    @staticmethod
    def with_wrong_dimension(buffer):
        """Write <dimension ref="A1"/> like the WMoS export, though the sheet is wider."""
        result = BytesIO()
        with ZipFile(buffer) as source, ZipFile(result, 'w') as target:
            for entry in source.infolist():
                data = source.read(entry)
                if entry.filename == 'xl/worksheets/sheet1.xml':
                    data = re.sub(rb'<dimension ref="[^"]*"/>', b'<dimension ref="A1"/>', data)
                target.writestr(entry, data)
        return result

    def test_report_with_wrong_stored_dimension_is_read_in_full(self):
        self.upload(wrong_dimension=True)
        self.assertEqual(WmosReportRow.objects.count(), 2)
        self.assertEqual(WmosReportRow.objects.first().details['LPN'], 'LP0')

    def create_claim_from_report(self):
        response = self.client.post(reverse('claim_new'), {
            'document_date': '2026-11-24', 'status': 'open', 'department': '88',
            'branch': '88126', 'reporter': 'WMoS Tester', 'warehouse': 'CDC', 'seal_status': 'ปกติ',
            'items-TOTAL_FORMS': '1', 'items-INITIAL_FORMS': '0', 'items-0-status': 'open',
            'items-0-item_code': '919757', 'items-0-po_no': '7000141686',
            'items-0-shipment_no': '890159068',
            'items-0-wmos_shipped_mu': '999',
            'items-0-load': '4', 'items-0-st_claim': '1',
        })
        self.assertEqual(response.status_code, 302)
        return ClaimItem.objects.get()

    def test_upload_lookup_and_save_claim_snapshot(self):
        self.upload()
        parameters = {'branch': '88126', 'item': '919757'}
        result = self.client.get(reverse('wmos_lookup'), parameters).json()
        self.assertEqual(result['state'], 'matched')
        self.assertEqual(result['details']['LPN'], ['LP0', 'LP1'])
        self.assertNotIn('Shipped QTY (MU)', result['details'])
        self.assertEqual(result['values']['item_name'], 'Product master')
        self.assertEqual(result['values']['sup_code'], '95734')
        quantities = self.client.get(reverse('wmos_lookup'), {
            'shipment': '890159068', 'item': '919757',
        }).json()['quantities']
        self.assertEqual(quantities, {'wmos_shipped_mu': '18.000', 'wmos_shipped_cs': '20.000'})
        line = self.create_claim_from_report()
        self.assertEqual(line.claim.branch_name, 'Store master')
        self.assertEqual(line.item_name, 'Product master')
        self.assertEqual(line.shipment_no, '890159068')
        self.assertEqual(line.wmos_shipped_mu, 18)
        self.assertEqual(line.wmos_shipped_cs, 20)
        self.assertEqual(line.diff, 17)
        self.assertEqual(line.wmos_details['LPN'], ['LP0', 'LP1'])
        self.assertEqual(line.wmos_last_updated, timezone.make_aware(datetime(2026, 11, 21, 0, 3)))
        export = self.client.get(reverse('claim_export_excel', args=[line.claim_id]))
        workbook = load_workbook(BytesIO(b''.join(export.streaming_content)))
        self.assertEqual(workbook.active['A6'].value, datetime(2026, 11, 21))
        response = self.client.get(reverse('claim_edit', args=[line.claim_id]))
        sup_code = response.context['items'].forms[0]['sup_code']
        self.assertTrue(sup_code.field.disabled)
        self.assertEqual(sup_code.value(), '95734')

    def test_edit_refreshes_legacy_snapshot_without_quantity_change(self):
        self.upload()
        line = self.create_claim_from_report()
        ClaimItem.objects.filter(pk=line.pk).update(wmos_details={'LPN': ['old']}, wmos_last_updated=None)
        claim = line.claim
        response = self.client.post(reverse('claim_edit', args=[claim.pk]), {
            'document_date': claim.document_date.isoformat(), 'status': claim.status,
            'department': claim.department, 'branch': claim.branch, 'branch_name': claim.branch_name,
            'reporter': claim.reporter, 'warehouse': claim.warehouse, 'seal_status': claim.seal_status,
            'version': claim.updated_at.isoformat(),
            'items-TOTAL_FORMS': '1', 'items-INITIAL_FORMS': '1', 'items-0-id': str(line.pk),
            'items-0-item_code': line.item_code, 'items-0-po_no': line.po_no,
            'items-0-shipment_no': line.shipment_no, 'items-0-status': line.status,
            'items-0-wmos_ops_type': line.wmos_ops_type, 'items-0-item_name': line.item_name,
            'items-0-supplier': line.supplier, 'items-0-st_claim': str(line.st_claim),
        })
        self.assertRedirects(response, reverse('claim_edit', args=[claim.pk]))
        line.refresh_from_db()
        self.assertEqual(line.wmos_shipped_mu, 18)
        self.assertEqual(line.wmos_details['LPN'], ['LP0', 'LP1'])
        self.assertIsNotNone(line.wmos_last_updated)

    def test_ambiguous_match_and_failed_replace(self):
        self.upload(conflicting=True)
        values = {'branch': '126', 'item': '919757'}
        self.assertEqual(self.client.get(reverse('wmos_lookup'), values).json()['state'], 'ambiguous')
        self.assertEqual(self.client.get(reverse('wmos_lookup'), {**values, 'po': '7000141687'}).json()['count'], 1)
        self.upload(invalid=True)
        self.assertEqual(WmosImport.objects.get().row_count, 2)
        self.assertEqual(WmosReportRow.objects.filter(po='7000141687').count(), 1)

    def test_cascading_choices_keep_multiple_items_under_one_pot(self):
        self.upload()
        for store, shipment, pot, item in [
            ('126', '890159068', '7000141686', '919758'),
            ('126', '890159068', '7000141687', '919759'),
            ('126', '890159099', '7000141688', '919760'),
            ('127', '890159100', '7000141689', '919761'),
        ]:
            WmosReportRow.objects.create(
                store=store, shipment=shipment, po=pot, item=item,
                details={'Description': 'Report item'}, shipped_mu=2, shipped_cs=1,
            )
        url = reverse('wmos_lookup')

        def choices(stage, field, **params):
            response = self.client.get(url, {'stage': stage, 'branch': '88126', **params})
            self.assertEqual(response.status_code, 200)
            return [entry['values'][field] for entry in response.json()['results']]

        self.assertEqual(choices('shipment', 'shipment_no'), ['890159068', '890159099'])
        self.assertEqual(choices('pot', 'po_no', shipment='890159068'), ['7000141686', '7000141687'])
        self.assertEqual(choices('item', 'item_code', shipment='890159068'), [])
        scope = {'shipment': '890159068', 'po': '7000141686'}
        self.assertEqual(choices('item', 'item_code', **scope), ['919757', '919758'])
        self.assertEqual(choices('item', 'item_code', **scope, q='919758'), ['919758'])
        first = self.client.get(url, {'branch': '88126', 'item': '919757', **scope}).json()
        second = self.client.get(url, {'branch': '88126', 'item': '919758', **scope}).json()
        self.assertEqual(first['quantities']['wmos_shipped_mu'], '18.000')
        self.assertEqual(second['quantities']['wmos_shipped_mu'], '2.000')

    def test_qty_requires_ops_type_when_shipment_contains_both_types(self):
        self.upload()
        scope = {'shipment': '890159068', 'po': '7000141686', 'item': '919757'}
        WmosReportRow.objects.create(
            store='126', **scope, ops_type='NM',
            details={'Description': 'Report item'}, shipped_mu=7, shipped_cs=1,
        )
        url = reverse('wmos_lookup')
        parameters = {**scope, 'branch': '88126'}
        response = self.client.get(url, parameters).json()
        self.assertEqual(response['state'], 'choose_ops')
        self.assertEqual(response['quantities'], {})
        options = self.client.get(url, {**parameters, 'stage': 'ops'}).json()['results']
        self.assertEqual([option['values']['wmos_ops_type'] for option in options], ['NM', 'XD'])
        for ops, expected in [('NM', '7.000'), ('XD', '18.000')]:
            response = self.client.get(url, {**parameters, 'ops_type': ops}).json()
            self.assertEqual(response['quantities']['wmos_shipped_mu'], expected)

        data = {'shipment_no': scope['shipment'], 'po_no': scope['po'], 'item_code': scope['item'],
                'status': 'open', 'load': '3', 'st_claim': '1'}
        form = ClaimItemForm(data, branch='88126')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIn('wmos_ops_type', form.missing)
        self.assertIn('wmos_ops_type', ClaimItemForm({**data, 'wmos_ops_type': 'bad'}, branch='88126').errors)
        form = ClaimItemForm({**data, 'wmos_ops_type': 'NM'}, branch='88126')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save(commit=False).wmos_shipped_mu, 7)

    def test_repeated_report_rows_are_included_in_quantity_total(self):
        self.upload()
        scope = {'shipment': '890159068', 'po': '7000141686', 'item': '919757'}
        WmosReportRow.objects.create(
            store='126', **scope, ops_type='XD', shipped_mu=1, shipped_cs=1,
            details={'LPN': 'LP0', 'Order ID': 'O123', 'Description': 'Report item'},
        )
        url = reverse('wmos_lookup')
        parameters = {**scope, 'branch': '88126'}
        result = self.client.get(url, parameters).json()
        self.assertEqual(result['state'], 'matched')
        self.assertEqual(result['count'], 3)
        self.assertEqual(result['quantities'], {'wmos_shipped_mu': '19.000', 'wmos_shipped_cs': '21.000'})
        self.assertEqual(result['details']['LPN'], ['LP0', 'LP1'])
        data = {'shipment_no': scope['shipment'], 'po_no': scope['po'], 'item_code': scope['item'],
                'status': 'open', 'load': '3', 'st_claim': '1'}
        form = ClaimItemForm(data, branch='88126')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save(commit=False).diff, 18)
