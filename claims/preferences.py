import json
import re

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils.functional import SimpleLazyObject
from django.views.decorators.http import require_POST

from .models import UserPreference


HEX_COLOR = re.compile(r'#[0-9a-f]{6}')
MAX_PRESETS = 20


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
    color, presets = data.get('color'), data.get('presets')
    if not isinstance(color, str) or not isinstance(presets, list):
        return error('ข้อมูลไม่ถูกต้อง')
    if len(presets) > MAX_PRESETS:
        return error('เก็บสีได้ไม่เกิน 20 ช่อง')
    # A blank color keeps the default of the current theme.
    colors = [*presets, color] if color else presets
    if not all(isinstance(value, str) and HEX_COLOR.fullmatch(value) for value in colors):
        return error('รหัสสีไม่ถูกต้อง')
    presets = list(dict.fromkeys(presets))
    UserPreference.objects.update_or_create(
        user=request.user, defaults={'required_color': color, 'color_presets': presets},
    )
    return JsonResponse({'color': color, 'presets': presets})
