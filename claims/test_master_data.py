from io import BytesIO

from django.contrib.auth.models import Permission, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from openpyxl import Workbook

from .models import MasterImport, ProductMaster, StoreMaster


class MasterDataTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('officer')
        self.user.user_permissions.add(*Permission.objects.filter(codename__in=['add_claim', 'manage_master_data']))
        self.client.force_login(self.user)
        self.url = reverse('master_data')

    def workbook(self, item_code=100009, duplicate=False):
        book = Workbook()
        stores = book.active
        stores.title = 'Store Master'
        stores.append(['Dry store master'])
        stores.append(['Store\nNo.', 'Store Code', 'Store Name', 'ชื่อไทย'])
        stores.append([1, 88001, 'Ladprao', 'ลาดพร้าว'])
        items = book.create_sheet('Item Master ')
        items.append(['Item', 'Description ', 'Supplier Name', 'Merch Type', 'Supp No.', 'GTIN/Non-GTIN'])
        items.append([item_code, 'Product', 'Supplier', '1 - Food', '095379', 'GTIN'])
        if duplicate:
            items.append([item_code, 'Duplicate', None])
        else:
            items.append([f'{item_code}\u00a0', 'Product', None])
        stream = BytesIO()
        book.save(stream)
        return SimpleUploadedFile('master.xlsx', stream.getvalue())

    def test_upload_replaces_master_and_supplies_exact_lookups(self):
        self.assertRedirects(self.client.post(self.url, {'workbook': self.workbook()}), self.url)
        self.assertRedirects(self.client.post(self.url, {'workbook': self.workbook(100010)}), self.url)
        self.assertEqual(list(ProductMaster.objects.values_list('code', flat=True)), ['100010'])
        product = ProductMaster.objects.get(code='100010')
        self.assertEqual((product.supplier_code, product.gtin_type), ('095379', 'GTIN'))
        ProductMaster.objects.create(code='200001', name='Other product', category='2 - Non-Food')
        items = self.client.get(self.url, {'category': '1 - Food'})
        self.assertContains(items, '100010')
        self.assertNotContains(items, '200001')
        stores = self.client.get(self.url, {'section': 'stores', 'q': '001'})
        self.assertContains(stores, '88001')
        for group, field, code, expected in [
            ('branch', 'branch', '001', {'branch': '88001', 'branch_name': 'ลาดพร้าว'}),
            ('branch', 'branch', '88001', {'branch': '88001', 'branch_name': 'ลาดพร้าว'}),
            ('product', 'item_code', '100010', {'item_code': '100010', 'item_name': 'Product', 'supplier': 'Supplier'}),
        ]:
            with self.subTest(code=code):
                response = self.client.get(reverse('claim_suggestions'), {
                    'group': group, 'field': field, 'q': code, 'exact': '1',
                })
                self.assertEqual(response.json()['results'][0]['values'], expected)

    def test_invalid_workbook_preserves_both_masters(self):
        self.client.post(self.url, {'workbook': self.workbook()})
        response = self.client.post(self.url, {'workbook': self.workbook(100010, duplicate=True)})
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(ProductMaster.objects.get().code, '100009')
        self.assertEqual(StoreMaster.objects.get().code, '88001')
        self.assertEqual(MasterImport.objects.get().product_count, 1)

    def test_viewer_cannot_upload(self):
        self.client.force_login(User.objects.create_user('viewer'))
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {'workbook': self.workbook()}).status_code, 403)
