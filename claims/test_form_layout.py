from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class ClaimFormLayoutTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser('layout-admin'))

    def test_claim_section_order_and_labels(self):
        response = self.client.get(reverse('claim_new'))
        fields = response.context['claim_fields']
        self.assertEqual([field.name for field in fields], [
            'received_date', 'received_time', 'branch', 'branch_name',
            'paper_date', 'paper_time', 'warehouse', 'approver',
        ])
        self.assertEqual([str(field.label) for field in fields[:2]], ['Receipt Date', 'เวลาลงสินค้าเสร็จ'])
        self.assertEqual([str(field.label) for field in fields[4:6]], ['E-mail in Date', 'E-mail in Time'])
        self.assertEqual(response.context['transport_fields'][0].name, 'carrier')

    def test_warehouse_choices_show_bu_number(self):
        response = self.client.get(reverse('claim_new'))
        self.assertContains(response, '<option value="CDC Dry">CDC Dry 890</option>', html=True)

    def test_shipment_and_pot_are_not_marked_as_required(self):
        response = self.client.get(reverse('claim_new'))
        for name in ('shipment_no', 'po_no'):
            self.assertContains(response, f'<div class="field item-field-{name}">')
        self.assertContains(response, '<div class="field item-field-item_code field-required">')

    def test_item_quantity_label(self):
        response = self.client.get(reverse('claim_new'))
        self.assertEqual(str(response.context['items'].forms[0]['st_claim'].label), 'ST QTY')
