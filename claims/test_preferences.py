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

    def send(self, **data):
        return self.client.post(self.url, data, content_type='application/json')

    def test_color_is_saved_per_account_and_rendered(self):
        self.assertEqual(self.send(action='apply', color='#12AB34').json()['color'], '#12ab34')
        self.assertContains(self.client.get(reverse('claim_list')), '--required-background:#12ab34')
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse('claim_list')), '--required-background')

    def test_reset_restores_default_and_keeps_presets(self):
        self.send(action='save_preset', name='ฟ้า', color='#aaddff')
        self.send(action='apply', color='#aaddff')
        self.assertEqual(self.send(action='reset').json(), {'color': '', 'presets': [{'name': 'ฟ้า', 'color': '#aaddff'}]})

    def test_preset_add_replace_and_delete(self):
        self.send(action='save_preset', name='A', color='#111111')
        self.send(action='save_preset', name='B', color='#222222')
        replaced = self.send(action='save_preset', name='A', color='#333333').json()['presets']
        self.assertEqual(replaced, [{'name': 'A', 'color': '#333333'}, {'name': 'B', 'color': '#222222'}])
        self.assertEqual(self.send(action='delete_preset', name='A').json()['presets'], [{'name': 'B', 'color': '#222222'}])

    def test_preset_limit(self):
        presets = [{'name': str(n), 'color': '#000000'} for n in range(MAX_PRESETS)]
        UserPreference.objects.create(user=self.user, color_presets=presets)
        self.assertEqual(self.send(action='save_preset', name='extra', color='#ffffff').status_code, 400)
        self.assertEqual(self.send(action='save_preset', name='0', color='#ffffff').status_code, 200)

    def test_invalid_input_rejected(self):
        for data in [{'action': 'apply', 'color': 'red;}'}, {'action': 'apply', 'color': '#fff'}, {'action': 'apply', 'color': '#ffffff\n'},
                     {'action': 'save_preset', 'color': '#ffffff', 'name': ' '}, {'action': 'save_preset', 'color': '#ffffff', 'name': 'x' * 31}, {'action': 'other'}]:
            with self.subTest(data=data):
                self.assertEqual(self.send(**data).status_code, 400)
        for body in ['[]', '{']:
            self.assertEqual(self.client.post(self.url, body, content_type='application/json').status_code, 400)

    def test_requires_login_post_and_csrf(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(strict.post(self.url, {'action': 'reset'}, content_type='application/json').status_code, 403)
        self.client.logout()
        self.assertEqual(self.send(action='reset').status_code, 302)
        self.assertNotContains(self.client.get(reverse('login')), 'field-color-dialog')

    def test_tone_picks_readable_text(self):
        self.assertEqual([color_tone(c) for c in ('#ffffff', '#fff4c7', '#000000', '#102d50')], ['light', 'light', 'dark', 'dark'])
