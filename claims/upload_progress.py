import logging
import os
import shutil
import threading
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from django.conf import settings
from django.contrib.auth.decorators import login_required, permission_required
from django.core.cache import caches
from django.db import connections
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

logger = logging.getLogger(__name__)
MANAGE_PERMISSION = 'claims.manage_master_data'
FAILED_MESSAGE = 'นำเข้าไม่สำเร็จ กรุณาตรวจสอบไฟล์และลองอีกครั้ง'


def progress_cache():
    return caches['shared']


def progress_key(request, upload_id):
    try:
        return f'upload-progress:{request.user.pk}:{UUID(upload_id).hex}'
    except (ValueError, AttributeError):
        return None


def tracker(key):
    def update(percent, message, **extra):
        if key:
            progress_cache().set(key, {'percent': percent, 'message': message, **extra})
    return update


def track_upload(request):
    return tracker(progress_key(request, request.POST.get('progress_id', '')))


def wants_background(request):
    return (settings.CLAIMS_BACKGROUND_IMPORTS and request.headers.get('Accept') == 'application/json'
            and progress_key(request, request.POST.get('progress_id', '')) is not None)


def start_background_import(request, upload, job, success_url, known_errors):
    """Run ``job(path, filename, update)`` in a thread and answer 202 at once.

    The browser polls ``upload_progress`` until the state is ``done`` or ``error``.
    ``job`` returns the success message; an exception listed in ``known_errors``
    supplies the error message shown to the user.
    """
    update = track_upload(request)
    filename = upload.name
    # Django deletes its own temporary upload when the request ends, so keep a copy.
    with NamedTemporaryFile(suffix=Path(filename).suffix.lower(), delete=False) as copy:
        upload.seek(0)
        shutil.copyfileobj(upload, copy)
    update(0, 'ได้รับไฟล์แล้ว กำลังเริ่มนำเข้า', state='processing')

    def run():
        try:
            message = job(copy.name, filename, update)
        except known_errors as error:
            update(0, str(error), state='error')
        except Exception:
            logger.exception('Background import of %s failed', filename)
            update(0, FAILED_MESSAGE, state='error')
        else:
            update(100, message, state='done', url=success_url)
        finally:
            os.remove(copy.name)

    launch(run, f'import-{filename}')
    return JsonResponse({'state': 'processing'}, status=202)


def launch(task, name):
    def target():
        try:
            task()
        finally:
            # This thread opened its own database connection; release it.
            connections.close_all()

    threading.Thread(target=target, name=name, daemon=True).start()


@never_cache
@login_required
@permission_required(MANAGE_PERMISSION, raise_exception=True)
@require_GET
def upload_progress(request, upload_id):
    key = progress_key(request, str(upload_id))
    return JsonResponse(progress_cache().get(key) or {})
