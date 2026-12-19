import csv
import re
from datetime import timedelta
from tempfile import TemporaryFile
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction, IntegrityError
from django.db.models import Q
from django.http import FileResponse, HttpResponse, JsonResponse
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.dateparse import parse_datetime
from django.shortcuts import get_object_or_404, redirect, render
from . import history
from .document_numbers import (
    NUMBER_PREFIX, allocate_document_number, canonical_number, find_claim, lock_number, next_document_number,
)
from .forms import ClaimForm, ItemFormSet
from .models import Claim, DocumentReservation
from .csv_export import write_claims
from .excel_export import REPORT_CONTENT_TYPE, write_report


RESERVATION_DURATION = timedelta(seconds=30)
MAX_SELECTED = 500


def reservation_owner(request):
    return salted_hmac('claims.document-reservation', request.session.session_key, algorithm='sha256').hexdigest()


def reserved_elsewhere(number, owner):
    return DocumentReservation.objects.filter(number=number, expires_at__gt=timezone.now()).exclude(owner=owner).exists()


def matches_version(value, claim):
    try:
        return bool(value) and parse_datetime(value) == claim.updated_at
    except (ValueError, TypeError):
        return False


def filtered(request):
    qs = Claim.objects.select_related('created_by')
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(branch__icontains=q) | Q(branch_name__icontains=q))
    status = request.GET.get('status', '')
    if status:
        qs = qs.filter(status=status)
    return qs


@login_required
@permission_required('claims.view_claim', raise_exception=True)
def claim_list(request):
    return render(request, 'claims/list.html', {'page': Paginator(filtered(request), 20).get_page(request.GET.get('page')), 'statuses': Claim.STATUS})


@login_required
@permission_required('claims.change_claim', raise_exception=True)
@require_POST
def claim_status(request, pk):
    status = request.POST.get('status', '')
    previous = request.POST.get('previous_status', '')
    allowed = dict(Claim.STATUS)
    if status not in allowed or previous not in allowed:
        return JsonResponse({'error': 'สถานะไม่ถูกต้อง'}, status=400)
    with transaction.atomic():
        claim = get_object_or_404(Claim.objects.select_for_update(), pk=pk)
        if claim.status != previous or not matches_version(request.POST.get('version'), claim):
            return JsonResponse({'error': 'สถานะถูกเปลี่ยนโดยผู้ใช้อื่นแล้ว กรุณาโหลดหน้าใหม่'}, status=409)
        if claim.missing_count and status not in (claim.status, *Claim.INCOMPLETE_STATUSES):
            return JsonResponse({'error': f'ยังขาดข้อมูลจำเป็น {claim.missing_count} ช่อง กรุณากรอกให้ครบก่อนเปลี่ยนสถานะ'}, status=400)
        if claim.status != status:
            change = {'field': 'status', 'item': '', 'kind': 'changed', 'old': claim.get_status_display(), 'new': allowed[status]}
            claim.status = status
            claim.updated_by = request.user
            claim.save(update_fields=['status', 'updated_by', 'updated_at'])
            history.record(claim, request.user, 'status', [change])
    return JsonResponse({'status': claim.status, 'label': claim.get_status_display(), 'version': claim.updated_at.isoformat()})


@login_required
def claim_edit(request, pk=None):
    if not request.user.has_perm('claims.change_claim' if pk else 'claims.add_claim'):
        raise PermissionDenied
    if request.method != 'POST':
        return edit_claim(request, pk)
    # Number locks and row locks below last until this transaction ends.
    with transaction.atomic():
        return edit_claim(request, pk)


def edit_claim(request, pk):
    reservation_conflict = False
    existing = None
    data = request.POST.copy() or None
    # A number the system filled in is only a preview: the final one is assigned while saving.
    auto_number = not pk
    preview = ''
    if request.method == 'POST':
        number = canonical_number(get_object_or_404(Claim, pk=pk).number if pk
                                  else request.POST.get('document_number', '').strip())
        prefix = NUMBER_PREFIX.match(number)
        auto_number = bool(not pk and prefix and request.POST.get('auto_number') == '1')
        if auto_number:
            preview, number = number, prefix[0]
            data['document_number'] = number
        if number and len(number) <= 40:
            lock_number(number)
            reservation_conflict = reserved_elsewhere(number, reservation_owner(request))
        existing = find_claim(number) if not pk and number and not reservation_conflict else None
        if existing and request.POST.get('interactive_number') != '1':
            if not request.user.has_perm('claims.change_claim'):
                raise PermissionDenied
            messages.info(request, 'พบเลขที่เอกสารเดิม โหลดข้อมูลแล้ว กรุณาตรวจสอบและกดบันทึกเพื่ออัปเดตเอกสารเดิม')
            return redirect('claim_edit', pk=existing.pk)
    queryset = Claim.objects.select_for_update() if request.method == 'POST' else Claim.objects.all()
    instance = get_object_or_404(queryset, pk=pk) if pk else Claim()
    version = request.POST.get('version', '') if request.method == 'POST' else (instance.updated_at.isoformat() if pk else '')
    conflict = bool(pk and request.method == 'POST' and not matches_version(version, instance))
    before = history.snapshot(instance) if request.method == 'POST' else None
    form = ClaimForm(data, instance=instance, initial={} if pk or data else {'document_number': next_document_number()})
    branch = request.POST.get('branch', '').strip() if request.method == 'POST' else instance.branch
    items = ItemFormSet(data, instance=instance, prefix='items', form_kwargs={
        'branch': branch, 'branch_changed': bool(pk and branch != instance.branch),
    })
    if request.method == 'POST':
        form_valid, items_valid = form.is_valid(), items.is_valid()
        if conflict:
            form.add_error(None, 'เอกสารนี้มีการแก้ไขหลังจากคุณเปิดหน้า ระบบไม่ได้บันทึกทับ ข้อมูลที่คุณกรอกยังอยู่ด้านล่าง กรุณาเปิดข้อมูลล่าสุดเพื่อเปรียบเทียบแล้วแก้ไขจากฉบับล่าสุด')
        if reservation_conflict:
            form.add_error(None, 'เลขที่เอกสารนี้กำลังถูกใช้งานในเซสชันอื่น ข้อมูลของคุณยังอยู่ในฟอร์ม')
        if form_valid and items_valid and not conflict and not reservation_conflict and not existing:
            try:
                with transaction.atomic():
                    missing = len(form.missing) + items.missing_count()
                    claim = form.save(commit=False)
                    claim.missing_count = missing
                    incomplete = bool(missing) and claim.status != 'cancelled'
                    if incomplete:
                        claim.status = 'processing'
                    if not claim.branch_name:
                        names = {item.wmos_branch_name for item in items.forms if item.wmos_branch_name}
                        if len(names) == 1:
                            claim.branch_name = names.pop()
                    if not pk:
                        claim.created_by = request.user
                        claim.number = allocate_document_number(form.cleaned_data['document_number'])
                    claim.updated_by = request.user
                    claim.save()
                    items.instance = claim
                    items.save()
                    history.record(claim, request.user, 'update' if pk else 'create',
                                   history.changes_since(before, claim) if pk else [])
                    DocumentReservation.objects.filter(number=canonical_number(claim.number), owner=reservation_owner(request)).delete()
            except IntegrityError:
                if not pk and find_claim(form.cleaned_data['document_number']):
                    form.add_error('document_number', 'เลขที่นี้เพิ่งถูกบันทึกโดยผู้ใช้อื่น กรุณาโหลดเอกสารเดิม')
                else:
                    raise
            else:
                if preview and preview not in (prefix[0], claim.number):
                    messages.info(request, f'เลขที่ {preview} ถูกใช้แล้ว ระบบใช้เลขที่ {claim.number} แทน')
                if incomplete:
                    messages.warning(request, f'บันทึก {claim.number} แล้ว แต่ยังขาดข้อมูลจำเป็น {missing} ช่อง สถานะจึงเป็นกำลังดำเนินการ')
                else:
                    messages.success(request, f'บันทึก {claim.number} เรียบร้อยแล้ว')
                return redirect('claim_edit', pk=claim.pk)
    if auto_number and data:
        data['document_number'] = next_document_number(data['document_number'])
    fields = list(form)
    transport = next(index for index, field in enumerate(fields) if field.name == 'carrier')
    return render(request, 'claims/form.html', {
        'auto_number': auto_number,
        'form': form, 'items': items, 'claim': instance, 'version': version,
        'conflict': conflict, 'reservation_conflict': reservation_conflict,
        'meta_fields': fields[:3], 'claim_fields': fields[3:transport], 'transport_fields': fields[transport:],
        'history': history.entries(instance) if instance.pk else [],
    }, status=409 if conflict or reservation_conflict else 200)


@never_cache
@login_required
@require_POST
@transaction.atomic
def document_reservation(request):
    can_add = request.user.has_perm('claims.add_claim')
    can_change = request.user.has_perm('claims.change_claim')
    if not (can_add or can_change):
        raise PermissionDenied
    number = request.POST.get('number', '').strip()
    if request.POST.get('action') == 'next':
        if number and not NUMBER_PREFIX.fullmatch(number):
            return JsonResponse({'state': 'invalid'}, status=400)
        return JsonResponse({'state': 'next', 'number': next_document_number(number)})
    if not re.fullmatch(r'[\w./-]{1,40}', number):
        return JsonResponse({'state': 'invalid'}, status=400)
    number = canonical_number(number)
    owner = reservation_owner(request)
    lock_number(number)
    if request.POST.get('action') == 'release':
        DocumentReservation.objects.filter(number=number, owner=owner).delete()
        return JsonResponse({'state': 'released'})
    DocumentReservation.objects.filter(expires_at__lte=timezone.now()).delete()
    if reserved_elsewhere(number, owner):
        return JsonResponse({'state': 'busy'}, status=409)
    claim = find_claim(number)
    editing = claim and request.POST.get('claim') == str(claim.pk)
    if claim and not editing:
        return JsonResponse({'state': 'exists', 'url': reverse('claim_edit', args=[claim.pk]) if can_change else None})
    if not (can_change if editing else can_add):
        raise PermissionDenied
    if not editing and (NUMBER_PREFIX.fullmatch(number) or not NUMBER_PREFIX.match(number)):
        return JsonResponse({'state': 'available'})
    DocumentReservation.objects.update_or_create(
        number=number, defaults={'owner': owner, 'expires_at': timezone.now() + RESERVATION_DURATION},
    )
    return JsonResponse({'state': 'reserved'})


@never_cache
@login_required
@require_GET
def find_document(request):
    if not (request.user.has_perm('claims.add_claim') or request.user.has_perm('claims.change_claim')):
        raise PermissionDenied
    number = request.GET.get('number', '').strip()
    if not number or len(number) > 40:
        return JsonResponse({'error': 'Invalid document number'}, status=400)
    claim = find_claim(number)
    if claim is None:
        return JsonResponse({'found': False})
    if not request.user.has_perm('claims.change_claim'):
        raise PermissionDenied
    return JsonResponse({'found': True, 'url': reverse('claim_edit', args=[claim.pk])})


@login_required
@permission_required('claims.view_claim', raise_exception=True)
def export_csv(request, pk=None):
    claims = filtered(request)
    if pk is not None:
        selected = get_object_or_404(Claim, pk=pk)
        claims = Claim.objects.filter(pk=selected.pk)
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    filename = f"{re.sub(r'[^A-Za-z0-9_.-]', '_', selected.number)}.csv" if pk is not None else 'cdc-claims.csv'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response.write('\ufeff')
    writer = csv.writer(response)
    write_claims(writer, claims.select_related('created_by', 'updated_by').prefetch_related('items').iterator(chunk_size=500))
    return response


@login_required
@permission_required('claims.view_claim', raise_exception=True)
@require_GET
def export_excel(request, pk=None):
    claims = filtered(request)
    filename = 'cdc-claims.xlsx'
    selected = request.GET.getlist('id')
    if pk is not None:
        claim = get_object_or_404(Claim, pk=pk)
        claims = Claim.objects.filter(pk=pk)
        filename = f"{re.sub(r'[^A-Za-z0-9_.-]', '_', claim.number)}.xlsx"
    elif selected:
        # Documents ticked on the list page; any value that is not an id is ignored.
        claims = Claim.objects.filter(pk__in=[int(value) for value in selected[:MAX_SELECTED] if value.isdecimal()])
        filename = 'cdc-claims-selected.xlsx'
    claims = claims.select_related('created_by', 'updated_by')
    # Spool the workbook to disk; FileResponse closes the file when the download ends.
    output = TemporaryFile()
    write_report(output, claims.prefetch_related('items').iterator(chunk_size=500))
    output.seek(0)
    return FileResponse(output, as_attachment=True, filename=filename, content_type=REPORT_CONTENT_TYPE)


@login_required
@permission_required('claims.view_claim', raise_exception=True)
def print_center(request):
    return render(request, 'claims/print_center.html', {
        'page': Paginator(filtered(request), 20).get_page(request.GET.get('page')),
        'statuses': Claim.STATUS,
    })


@login_required
@permission_required('claims.view_claim', raise_exception=True)
def print_document(request, pk):
    claim = get_object_or_404(Claim.objects.select_related('created_by', 'updated_by').prefetch_related('items'), pk=pk)
    details = []
    for name in ClaimForm().fields:
        if name == 'document_number':
            continue
        field = Claim._meta.get_field(name)
        value = getattr(claim, name)
        if field.choices:
            value = getattr(claim, f'get_{name}_display')()
        details.append((field.verbose_name, value))
    return render(request, 'claims/print_document.html', {'claim': claim, 'details': details})
