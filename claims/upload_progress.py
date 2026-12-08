from pathlib import Path
from tempfile import gettempdir
from uuid import UUID

from django.contrib.auth.decorators import login_required, permission_required
from django.core.cache.backends.filebased import FileBasedCache
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET


progress_cache = FileBasedCache(
    str(Path(gettempdir()) / 'cdc-claim-upload-progress'), {'TIMEOUT': 900},
)


def progress_key(request, upload_id):
    try:
        return f'{request.user.pk}:{UUID(upload_id).hex}'
    except (ValueError, AttributeError):
        return None


def track_upload(request):
    key = progress_key(request, request.POST.get('progress_id', ''))

    def update(percent, message):
        if key:
            progress_cache.set(key, {'percent': percent, 'message': message})

    return update


@never_cache
@login_required
@permission_required('claims.add_claim', raise_exception=True)
@require_GET
def upload_progress(request, upload_id):
    key = progress_key(request, str(upload_id))
    return JsonResponse(progress_cache.get(key) or {})
