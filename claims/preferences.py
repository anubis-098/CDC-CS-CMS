import json
import re

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.utils.functional import SimpleLazyObject
from django.views.decorators.http import require_POST

from .models import UserPreference


HEX_COLOR = re.compile(r'#[0-9a-f]{6}')
MAX_PRESETS = 20
MAX_PRESET_NAME = 30


def color_tone(color):
    """Return 'light' when black text reads better on the color, else 'dark' (WCAG luminance)."""
    channels = [int(color[start:start + 2], 16) / 255 for start in (1, 3, 5)]
    red, green, blue = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 'light' if 0.2126 * red + 0.7152 * green + 0.0722 * blue > 0.179 else 'dark'


def field_color(request):
    """Expose the signed-in user's required-field color; queried only if a template uses it."""
    def load():
        user = getattr(request, 'user', None)
        if user is None or not user.is_authenticated:
            return {}
        preference = UserPreference.objects.filter(user=user).first()
        if preference is None:
            return {'color': '', 'presets': []}
        color = preference.required_color
        return {'color': color, 'tone': color_tone(color) if color else '', 'presets': preference.color_presets}
    return {'field_color': SimpleLazyObject(load)}


def error(message):
    return JsonResponse({'error': message}, status=400)


@login_required
@require_POST
def save_field_color(request):
    try:
        data = json.loads(request.body)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return error('ข้อมูลไม่ถูกต้อง')
    action = data.get('action')
    color = str(data.get('color', '')).lower()
    name = str(data.get('name', '')).strip()
    if action in ('apply', 'save_preset') and not HEX_COLOR.fullmatch(color):
        return error('รหัสสีไม่ถูกต้อง')
    if action == 'save_preset' and not 0 < len(name) <= MAX_PRESET_NAME:
        return error('กรอกชื่อพรีเซ็ต 1-30 ตัวอักษร')

    with transaction.atomic():
        UserPreference.objects.get_or_create(user=request.user)
        # Lock the row so two open tabs cannot drop each other's presets.
        preference = UserPreference.objects.select_for_update().get(user=request.user)
        presets = preference.color_presets
        if action == 'apply':
            preference.required_color = color
        elif action == 'reset':
            preference.required_color = ''
        elif action == 'save_preset':
            existing = next((preset for preset in presets if preset['name'] == name), None)
            if existing:
                existing['color'] = color
            elif len(presets) >= MAX_PRESETS:
                return error('บันทึกพรีเซ็ตได้ไม่เกิน 20 รายการ')
            else:
                presets.append({'name': name, 'color': color})
        elif action == 'delete_preset':
            preference.color_presets = [preset for preset in presets if preset['name'] != name]
        else:
            return error('ข้อมูลไม่ถูกต้อง')
        preference.save()
    return JsonResponse({'color': preference.required_color, 'presets': preference.color_presets})
