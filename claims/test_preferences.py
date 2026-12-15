from importlib import import_module

from django.apps import apps
from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from .models import UserPreference
from .preferences import MAX_PRESETS, color_tone


class FieldColorTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('member')
        self.other = User.objects.create_superuser('other')
        self.url = reverse('save_field_color')
        self.client.force_login(self.user)

    def send(self, color='', presets=()):
        return self.client.post(self.url, {'color': color, 'presets': list(presets)}, content_type='application/json')

    def test_settings_are_saved_per_account_and_rendered(self):
        self.assertEqual(self.send('#12ab34', ['#aaddff']).json(), {'color': '#12ab34', 'presets': ['#aaddff']})
        page = self.client.get(reverse('claim_list'))
        self.assertContains(page, '--required-background:#12ab34')
        self.assertContains(page, '["#aaddff"]')
        self.client.force_login(self.other)
        page = self.client.get(reverse('claim_list'))
        self.assertNotContains(page, '--required-background')
        self.assertNotContains(page, '#aaddff')

    def test_blank_color_restores_default_and_keeps_slots(self):
        self.send('#aaddff', ['#aaddff'])
        saved = self.send('', ['#aaddff', '#111111', '#aaddff']).json()
        self.assertEqual(saved, {'color': '', 'presets': ['#aaddff', '#111111']})
        self.assertNotContains(self.client.get(reverse('claim_list')), '--required-background')

    def test_slot_limit(self):
        colors = [f'#0000{n:02x}' for n in range(MAX_PRESETS + 1)]
        self.assertEqual(self.send('', colors[:-1]).status_code, 200)
        self.assertEqual(self.send('', colors).status_code, 400)

    def test_invalid_input_rejected(self):
        for body in ('[]', '{', '{}', '{"color": 1, "presets": []}', '{"color": "red;}", "presets": []}',
                     '{"color": "#fff", "presets": []}', '{"color": "#ffffff\\n", "presets": []}',
                     '{"color": "", "presets": ["bad"]}', '{"color": "", "presets": [1]}',
                     '{"color": "", "presets": "#ffffff"}'):
            with self.subTest(body=body):
                self.assertEqual(self.client.post(self.url, body, content_type='application/json').status_code, 400)
        self.assertFalse(UserPreference.objects.exists())

    def test_migration_keeps_colors_of_named_presets(self):
        preference = UserPreference.objects.create(user=self.user, color_presets=[
            {'name': 'A', 'color': '#111111'}, {'name': 'B', 'color': '#222222'}, {'name': 'C', 'color': '#111111'},
        ])
        import_module('claims.migrations.0016_color_presets_without_names').forwards(apps, None)
        preference.refresh_from_db()
        self.assertEqual(preference.color_presets, ['#111111', '#222222'])

    def test_requires_login_post_and_csrf(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(strict.post(self.url, {'color': '', 'presets': []}, content_type='application/json').status_code, 403)
        self.client.logout()
        self.assertEqual(self.send().status_code, 302)
        self.assertNotContains(self.client.get(reverse('login')), 'field-color-dialog')

    def test_tone_picks_readable_text(self):
        self.assertEqual([color_tone(c) for c in ('#ffffff', '#fff4c7', '#000000', '#102d50')], ['light', 'light', 'dark', 'dark'])
