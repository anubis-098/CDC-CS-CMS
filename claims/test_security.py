from io import BytesIO
from unittest import mock
from uuid import uuid4

from django.contrib.auth.models import Permission, User
from django.core.cache import caches
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import Workbook

from .models import ProductMaster


def run_now(task, name):
    task()


class LoginThrottleTests(TestCase):
    def setUp(self):
        caches['shared'].clear()
        self.user = User.objects.create_user('member', password='Correct-Password-951!')
        self.url = reverse('login')

    def attempt(self, password):
        return self.client.post(self.url, {'username': 'member', 'password': password})

    @override_settings(LOGIN_FAILURE_LIMIT=3)
    def test_repeated_failures_lock_even_the_correct_password(self):
        for _ in range(3):
            self.assertEqual(self.attempt('wrong').status_code, 200)
        locked = self.attempt('Correct-Password-951!')
        self.assertEqual(locked.status_code, 429)
        self.assertContains(locked, 'เข้าสู่ระบบผิดหลายครั้ง', status_code=429)
        self.assertNotIn('_auth_user_id', self.client.session)

    @override_settings(LOGIN_FAILURE_LIMIT=3)
    def test_success_resets_the_counter(self):
        self.attempt('wrong')
        self.attempt('wrong')
        self.assertRedirects(self.attempt('Correct-Password-951!'), '/claims/', fetch_redirect_response=False)
        self.client.logout()
        self.attempt('wrong')
        self.attempt('wrong')
        self.assertEqual(self.attempt('Correct-Password-951!').status_code, 302)


class SignedOutBackTests(TestCase):
    def test_pages_are_never_stored_by_the_browser(self):
        self.client.force_login(User.objects.create_superuser('back-admin'))
        for name in ('claim_list', 'claim_new', 'print_center', 'master_data', 'account_list', 'export_excel'):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertIn('no-store', response['Cache-Control'])

    def test_signing_out_requires_a_new_sign_in_and_hides_the_back_button(self):
        self.client.force_login(User.objects.create_superuser('back-admin'))
        self.assertContains(self.client.get(reverse('claim_list')), 'data-page-back')
        page = self.client.post(reverse('logout'), follow=True)
        self.assertRedirects(page, reverse('login'))
        self.assertNotContains(page, 'data-page-back')
        self.assertRedirects(self.client.get(reverse('claim_list')), f"{reverse('login')}?next=/claims/")


class MasterDataPermissionTests(TestCase):
    def setUp(self):
        self.officer = User.objects.create_user('officer')
        self.officer.user_permissions.add(Permission.objects.get(codename='add_claim'))
        self.manager = User.objects.create_user('manager')
        self.manager.user_permissions.add(*Permission.objects.filter(codename__in=['add_claim', 'manage_master_data']))
        self.url = reverse('master_data')

    def workbook(self, broken=False):
        book = Workbook()
        stores = book.active
        stores.title = 'Store Master'
        stores.append(['Store No.', 'Store Code', 'Store Name', 'ชื่อไทย'])
        stores.append([1, 88001, 'Ladprao', 'ลาดพร้าว'])
        items = book.create_sheet('Item Master')
        items.append(['Item', 'Description', 'Supplier Name'])
        items.append([100009, 'Product', 'Supplier'])
        if broken:
            items.append([100009, 'Different product', 'Supplier'])
        stream = BytesIO()
        book.save(stream)
        return SimpleUploadedFile('master.xlsx', stream.getvalue())

    def test_officer_can_browse_but_not_replace_data(self):
        self.client.force_login(self.officer)
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'data-master-upload')
        self.assertEqual(self.client.post(self.url, {'workbook': self.workbook()}).status_code, 403)
        self.assertEqual(self.client.post(reverse('wmos_upload')).status_code, 403)
        self.assertEqual(self.client.get(reverse('upload_progress', args=[uuid4()])).status_code, 403)
        self.assertFalse(ProductMaster.objects.exists())

    @mock.patch('claims.upload_progress.launch', run_now)
    def test_background_import_reports_progress_until_done(self):
        self.client.force_login(self.manager)
        upload_id = str(uuid4())
        response = self.client.post(self.url, {'workbook': self.workbook(), 'progress_id': upload_id},
                                    headers={'Accept': 'application/json'})
        self.assertEqual(response.status_code, 202)
        progress = self.client.get(reverse('upload_progress', args=[upload_id])).json()
        self.assertEqual((progress['state'], progress['url']), ('done', self.url))
        self.assertEqual(ProductMaster.objects.get().code, '100009')

    @mock.patch('claims.upload_progress.launch', run_now)
    def test_background_import_reports_workbook_errors(self):
        self.client.force_login(self.manager)
        upload_id = str(uuid4())
        self.client.post(self.url, {'workbook': self.workbook(broken=True), 'progress_id': upload_id},
                         headers={'Accept': 'application/json'})
        progress = self.client.get(reverse('upload_progress', args=[upload_id])).json()
        self.assertEqual(progress['state'], 'error')
        self.assertIn('รหัสซ้ำ', progress['message'])
        self.assertFalse(ProductMaster.objects.exists())
