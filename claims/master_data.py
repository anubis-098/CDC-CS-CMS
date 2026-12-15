import logging
from contextlib import contextmanager
from pathlib import Path
from zipfile import ZipFile

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods
from openpyxl import load_workbook
from pyxlsb import open_workbook

from .models import MasterImport, ProductMaster, StoreMaster, WmosImport
from .upload_progress import MANAGE_PERMISSION, start_background_import, track_upload, wants_background


logger = logging.getLogger(__name__)
MAX_UPLOAD_MB = 60
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024**2
MAX_UNCOMPRESSED_MB = 700


class WorkbookError(ValueError):
    pass


def check_workbook_size(upload):
    with ZipFile(upload) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > MAX_UNCOMPRESSED_MB * 1024**2:
            raise WorkbookError(f'ข้อมูลภายในไฟล์ Excel มีขนาดเกิน {MAX_UNCOMPRESSED_MB} MB')
    upload.seek(0)


def upload_result(request, message, *, success):
    if success:
        messages.success(request, message)
    if request.headers.get('Accept') == 'application/json':
        if success:
            return JsonResponse({'url': reverse('master_data')})
        return JsonResponse({'error': message}, status=400)
    if not success:
        messages.error(request, message)
    return redirect('master_data')


class MasterUploadForm(forms.Form):
    workbook = forms.FileField(label='ไฟล์ Excel (.xlsb หรือ .xlsx)')

    def clean_workbook(self):
        upload = self.cleaned_data['workbook']
        if Path(upload.name).suffix.lower() not in {'.xlsb', '.xlsx'}:
            raise forms.ValidationError('เลือกไฟล์ .xlsb หรือ .xlsx')
        if upload.size > MAX_UPLOAD_BYTES:
            raise forms.ValidationError(f'ไฟล์ Excel ต้องมีขนาดไม่เกิน {MAX_UPLOAD_MB} MB')
        return upload


@contextmanager
def workbook_rows(upload):
    if Path(upload.name).suffix.lower() == '.xlsb':
        with open_workbook(upload) as book:
            def rows(name):
                with book.get_sheet(name) as sheet:
                    for row in sheet.rows(sparse=True):
                        yield row[0].r + 1, [cell.v for cell in row]
            yield book.sheets, rows
    else:
        book = load_workbook(upload, read_only=True, data_only=True, keep_links=False)
        try:
            def rows(name):
                sheet = book[name]
                sheet.reset_dimensions()  # Ignore a wrong stored size, such as <dimension ref="A1"/>.
                yield from enumerate(sheet.iter_rows(values_only=True), start=1)
            yield book.sheetnames, rows
        finally:
            book.close()


def cell_text(value):
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def store_number(value):
    if value.isascii() and value.isdecimal():
        return value.lstrip('0') or '0'
    return value


def read_sheet(rows, name, model, columns, unique_fields, required_fields, optional_columns=()):
    records = []
    seen = {field: set() for field in unique_fields}
    products_by_code = {}
    ambiguous_product_metadata = set()
    indexes = None
    for line, row in rows(name):
        if indexes is None:
            headers = {' '.join(cell_text(value).casefold().split()): index for index, value in enumerate(row)}
            if not all(header in headers for header in columns if header not in optional_columns):
                if line >= 10:
                    break
                continue
            indexes = {field: headers[header] for header, field in columns.items() if header in headers}
            continue
        values = {
            field: cell_text(row[index]) if index < len(row) else ''
            for field, index in indexes.items()
        }
        if not any(values.values()):
            continue
        if 'number' in values:
            values['number'] = store_number(values['number'])
        if any(not values[field] for field in required_fields) or any(
            len(value) > model._meta.get_field(field).max_length or '\x00' in value
            for field, value in values.items()
        ):
            raise WorkbookError(f'ชีต {name} แถว {line} มีข้อมูลบังคับหายไปหรือข้อมูลไม่ถูกต้อง')
        if model is ProductMaster:
            key = values['code'].casefold()
            existing = products_by_code.get(key)
            metadata = ('supplier', 'category', 'supplier_code', 'gtin_type')
            if existing and existing.name == values['name'] and all(
                not getattr(existing, field) or not values.get(field) or getattr(existing, field) == values[field]
                for field in ('supplier', 'category')
            ):
                for field in metadata:
                    if (key, field) in ambiguous_product_metadata:
                        continue
                    if getattr(existing, field) and values.get(field) and getattr(existing, field) != values[field]:
                        setattr(existing, field, '')
                        ambiguous_product_metadata.add((key, field))
                    else:
                        setattr(existing, field, getattr(existing, field) or values.get(field, ''))
                continue
        for field in unique_fields:
            key = values[field].casefold()
            if key in seen[field]:
                raise WorkbookError(f'ชีต {name} แถว {line} มีรหัสซ้ำ ({values[field]})')
            seen[field].add(key)
        record = model(**values)
        records.append(record)
        if model is ProductMaster:
            products_by_code[key] = record
        if len(records) > 150_000:
            raise WorkbookError(f'ชีต {name} มีข้อมูลเกิน 150,000 แถว')
    if not records:
        raise WorkbookError(f'ชีต {name} ไม่มีข้อมูลหรือหัวคอลัมน์ไม่ตรงกับไฟล์ต้นแบบ')
    return records


def read_master_workbook(upload, update=None):
    try:
        check_workbook_size(upload)
        with workbook_rows(upload) as (names, rows):
            sheets = {name.strip().casefold(): name for name in names}
            if not {'store master', 'item master'} <= sheets.keys():
                if 'manifest summary' in sheets:
                    raise WorkbookError('ไฟล์นี้เป็นรายงาน WMoS กรุณาใช้ปุ่มอัปโหลด Report ในการ์ดสีม่วง')
                raise WorkbookError('ไฟล์ต้องมีทั้งชีต Store Master และ Item Master')
            if update:
                update(10, 'กำลังตรวจข้อมูลสาขา')
            stores = read_sheet(rows, sheets['store master'], StoreMaster, {
                'store no.': 'number', 'store code': 'code',
                'store name': 'name', 'ชื่อไทย': 'thai_name',
            }, ('number', 'code'), ('number', 'code', 'name'))
            if update:
                update(35, 'กำลังตรวจข้อมูลสินค้า')
            products = read_sheet(rows, sheets['item master'], ProductMaster, {
                'item': 'code', 'description': 'name', 'supplier name': 'supplier', 'merch type': 'category',
                'supp no.': 'supplier_code', 'gtin/non-gtin': 'gtin_type',
            }, ('code',), ('code', 'name'), optional_columns=('merch type', 'supp no.', 'gtin/non-gtin'))
    except WorkbookError:
        raise
    except Exception as error:
        # Excel readers raise different exceptions for malformed workbooks.
        raise WorkbookError('อ่านไฟล์ Excel ไม่สำเร็จ กรุณาตรวจสอบไฟล์และลองอีกครั้ง') from error
    return stores, products


@transaction.atomic
def replace_master_data(filename, user, stores, products):
    # Updating the singleton row serializes simultaneous imports.
    MasterImport.objects.update_or_create(pk=1, defaults={
        'filename': filename, 'uploaded_by': user,
        'store_count': len(stores), 'product_count': len(products),
    })
    StoreMaster.objects.all().delete()
    ProductMaster.objects.all().delete()
    StoreMaster.objects.bulk_create(stores, batch_size=1000)
    ProductMaster.objects.bulk_create(products, batch_size=1000)


def import_master_workbook(workbook, filename, user, update):
    stores, products = read_master_workbook(workbook, update)
    update(80, 'ตรวจสอบเสร็จแล้ว กำลังบันทึกสาขาและสินค้า')
    replace_master_data(filename, user, stores, products)
    logger.info('Master data replaced from %s by %s: %s stores, %s items', filename, user, len(stores), len(products))
    return f'อัปเดตข้อมูลแล้ว {len(stores):,} สาขา และ {len(products):,} สินค้า'


@login_required
@permission_required('claims.add_claim', raise_exception=True)
@require_http_methods(['GET', 'POST'])
def manage_master_data(request):
    can_manage = request.user.has_perm(MANAGE_PERMISSION)
    if request.method == 'POST' and not can_manage:
        raise PermissionDenied
    form = MasterUploadForm(request.POST, request.FILES) if request.method == 'POST' else MasterUploadForm()
    if request.method == 'POST' and form.is_valid():
        upload = form.cleaned_data['workbook']
        user = request.user
        if wants_background(request):
            def job(path, filename, update):
                with open(path, 'rb') as workbook:
                    return import_master_workbook(workbook, filename, user, update)
            return start_background_import(request, upload, job, reverse('master_data'), WorkbookError)
        update = track_upload(request)
        update(0, 'กำลังตรวจสอบไฟล์ Excel')
        try:
            message = import_master_workbook(upload, upload.name, user, update)
        except WorkbookError as error:
            form.add_error('workbook', str(error))
        else:
            update(100, 'บันทึกข้อมูลเรียบร้อย')
            return upload_result(request, message, success=True)
    if request.method == 'POST' and request.headers.get('Accept') == 'application/json':
        return upload_result(request, ' '.join(form.errors['workbook']), success=False)
    latest = MasterImport.objects.select_related('uploaded_by').filter(pk=1).first()
    section = 'stores' if request.GET.get('section') == 'stores' else 'items'
    query = request.GET.get('q', '').strip()[:150]
    category = request.GET.get('category', '').strip()[:100] if section == 'items' else ''
    categories = []
    if section == 'stores':
        records = StoreMaster.objects.order_by('code')
        if query:
            records = records.filter(
                Q(code__icontains=query) | Q(number__icontains=store_number(query)) |
                Q(name__icontains=query) | Q(thai_name__icontains=query)
            )
    else:
        records = ProductMaster.objects.order_by('code')
        categories = ProductMaster.objects.exclude(category='').order_by('category').values_list('category', flat=True).distinct()
        if category:
            records = records.filter(category=category)
        if query:
            records = records.filter(Q(code__icontains=query) | Q(name__icontains=query) | Q(supplier__icontains=query))
    page = Paginator(records, 30).get_page(request.GET.get('page'))
    return render(request, 'claims/master_data.html', {
        'form': form, 'latest': latest, 'section': section, 'query': query,
        'category': category, 'categories': categories, 'page': page,
        'wmos_latest': WmosImport.objects.select_related('uploaded_by').filter(pk=1).first(),
        'can_manage': can_manage,
    })
