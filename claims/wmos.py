import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from openpyxl import load_workbook

from .master_data import (
    MAX_UPLOAD_BYTES, MAX_UPLOAD_MB, WorkbookError, cell_text,
    check_workbook_size, store_number, upload_result,
)
from .models import ProductMaster, StoreMaster, WmosImport, WmosReportRow
from .upload_progress import MANAGE_PERMISSION, start_background_import, track_upload, wants_background

logger = logging.getLogger(__name__)
READ_ERRORS = (ValueError, OSError, KeyError, BadZipFile, ParseError)
READ_ERROR_MESSAGE = 'อ่าน Report ไม่สำเร็จ กรุณาตรวจสอบว่าไฟล์เปิดใน Excel ได้'


KEY_COLUMNS = {
    'Shipment ID': 'shipment', 'POT No.': 'po', 'Store No.': 'store',
    'Item': 'item', 'Last Updated': 'updated', 'OPS TYPE': 'ops_type',
}
QUANTITY_COLUMNS = {'Shipped QTY (MU)': 'shipped_mu', 'Shipped QTY (CS)': 'shipped_cs'}
REQUIRED_COLUMNS = KEY_COLUMNS.keys() | QUANTITY_COLUMNS.keys() | {'Store Name', 'Description', 'Sup Name'}
MAX_MATCH_ROWS = 5000
QUANTITY_BASIS = 'WMoS Quantity Basis'
SUM_QUANTITY_BASIS = 'Sum of matching WMoS rows'


def single_report_value(details, column):
    values = details.get(column, [])
    return values[0] if len(values) == 1 else ''


def report_datetime(value):
    if isinstance(value, datetime):
        result = value
    else:
        value = cell_text(value)
        if not value:
            return None
        try:
            result = datetime.fromisoformat(value)
        except ValueError:
            result = datetime.strptime(value, '%d-%m-%Y %H:%M')
    if timezone.is_naive(result):
        result = timezone.make_aware(result)
    return result.replace(second=0, microsecond=0)


def report_quantity(value):
    text = cell_text(value)
    if not text:
        return None
    quantity = Decimal(text.replace(',', ''))
    if not quantity.is_finite() or not 0 <= quantity < Decimal('100000000000'):
        raise InvalidOperation
    return quantity.quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)


def report_batches(upload, update=None):
    check_workbook_size(upload)
    book = load_workbook(upload, read_only=True, data_only=True, keep_links=False)
    try:
        names = {name.strip().casefold(): name for name in book.sheetnames}
        if 'manifest summary' not in names:
            raise WorkbookError('ไฟล์ต้องมีชีต Manifest summary')
        sheet = book[names['manifest summary']]
        # The stored size is only a progress estimate: some exporters write <dimension ref="A1"/>,
        # and read-only openpyxl would then cut every row to one cell unless it is reset.
        total = max(0, (sheet.max_row or 0) - 1)
        sheet.reset_dimensions()
        rows = sheet.values
        headers = [' '.join(cell_text(value).split()) for value in next(rows, ())]
        if not REQUIRED_COLUMNS <= set(headers):
            missing = ', '.join(sorted(REQUIRED_COLUMNS - set(headers)))
            raise WorkbookError(f'ไม่พบหัวคอลัมน์ {missing}')
        if update:
            update(4, 'ตรวจหัวตารางแล้ว กำลังอ่านและบันทึกแถวข้อมูล')
        key_indexes = {headers.index(header): field for header, field in KEY_COLUMNS.items()}
        quantity_indexes = {headers.index(header): field for header, field in QUANTITY_COLUMNS.items()}
        detail_indexes = {
            index: header for index, header in enumerate(headers)
            if header and header not in KEY_COLUMNS and header not in QUANTITY_COLUMNS
        }
        batch = []
        for line, row in enumerate(rows, start=2):
            if line > 400001:
                raise WorkbookError('Report มีข้อมูลเกิน 400,000 แถว')
            if len(row) < len(headers):
                row = (*row, *(None,) * (len(headers) - len(row)))
            values = {name: cell_text(row[index]) for index, name in key_indexes.items()}
            if not any(values.values()):
                continue
            if any(not values[field] for field in ('shipment', 'store', 'item')):
                raise WorkbookError(f'แถว {line} ขาด Shipment ID, Store No. หรือ Item')
            values['store'] = store_number(values['store'])
            if any(len(value) > 2000 or '\x00' in value for value in values.values()) or any(
                len(values[field]) > WmosReportRow._meta.get_field(field).max_length
                for field in ('shipment', 'po', 'store', 'item', 'ops_type')
            ):
                raise WorkbookError(f'แถว {line} มีรหัสยาวเกินกำหนดหรือมีอักขระไม่ถูกต้อง')
            try:
                values['updated'] = report_datetime(values['updated'])
            except ValueError:
                raise WorkbookError(f'แถว {line} มีค่า Last Updated ที่อ่านไม่ได้') from None
            for index, field in quantity_indexes.items():
                try:
                    values[field] = report_quantity(row[index])
                except InvalidOperation:
                    raise WorkbookError(f'แถว {line} มีค่า {headers[index]} ที่อ่านไม่ได้') from None
            details = {header: cell_text(row[index]) for index, header in detail_indexes.items() if row[index] is not None}
            batch.append(WmosReportRow(**values, details=details))
            if len(batch) == 2000:
                yield batch
                if update:
                    percentage = min(98, 4 + (94 * (line - 1) // total)) if total else 4
                    update(percentage, f'ตรวจและบันทึกถึงแถว {line - 1:,}')
                batch = []
        if batch:
            yield batch
    finally:
        book.close()


@transaction.atomic
def replace_report(upload, user, update=None, filename=None):
    filename = filename or upload.name
    latest, _ = WmosImport.objects.update_or_create(pk=1, defaults={'filename': filename, 'uploaded_by': user})
    WmosReportRow.objects.all().delete()
    count = 0
    for batch in report_batches(upload, update):
        WmosReportRow.objects.bulk_create(batch)
        count += len(batch)
    if not count:
        raise WorkbookError('ไม่พบข้อมูลในชีต Manifest summary')
    latest.row_count = count
    latest.save(update_fields=['row_count'])
    if update:
        update(99, 'กำลังยืนยันการบันทึก Report')
    logger.info('WMoS report replaced from %s by %s: %s rows', filename, user, count)
    return count


def import_report_file(path, filename, user, update):
    try:
        with open(path, 'rb') as report:
            count = replace_report(report, user, update, filename=filename)
    except WorkbookError:
        raise
    except READ_ERRORS as error:
        raise WorkbookError(READ_ERROR_MESSAGE) from error
    return f'อัปโหลด Report สำเร็จ {count:,} แถว'


@login_required
@permission_required(MANAGE_PERMISSION, raise_exception=True)
@require_POST
def upload_report(request):
    upload = request.FILES.get('report')
    if not upload or not upload.name.lower().endswith('.xlsx') or upload.size > MAX_UPLOAD_BYTES:
        error_message = f'เลือกไฟล์ Report .xlsx ขนาดไม่เกิน {MAX_UPLOAD_MB} MB'
    elif wants_background(request):
        user = request.user
        return start_background_import(
            request, upload, lambda path, filename, update: import_report_file(path, filename, user, update),
            reverse('master_data'), WorkbookError,
        )
    else:
        update = track_upload(request)
        update(0, 'กำลังตรวจสอบไฟล์ Report')
        try:
            count = replace_report(upload, request.user, update)
        except WorkbookError as error:
            error_message = str(error)
        except READ_ERRORS:
            error_message = READ_ERROR_MESSAGE
        else:
            update(100, 'บันทึก Report เรียบร้อย')
            return upload_result(request, f'อัปโหลด Report สำเร็จ {count:,} แถว', success=True)
    return upload_result(request, error_message, success=False)


def find_report_store(branch):
    return StoreMaster.objects.filter(Q(code__iexact=branch) | Q(number=store_number(branch))).first()


def report_choices(stage, branch, shipment, po, query, *, item=''):
    if (not branch or (stage != 'shipment' and not shipment)
            or (stage in {'item', 'ops'} and not po) or (stage == 'ops' and not item)):
        return []
    store = find_report_store(branch)
    rows = WmosReportRow.objects.filter(store=store.number if store else store_number(branch))
    if stage != 'shipment':
        rows = rows.filter(shipment=shipment)
    if stage in {'item', 'ops'}:
        rows = rows.filter(po=po)
    if stage == 'ops':
        rows = rows.filter(item=item)
    column, field = {
        'shipment': ('shipment', 'shipment_no'),
        'pot': ('po', 'po_no'),
        'item': ('item', 'item_code'),
        'ops': ('ops_type', 'wmos_ops_type'),
    }[stage]
    if query:
        rows = rows.filter(**{f'{column}__istartswith': query})
    codes = list(rows.exclude(**{column: ''})
                 .order_by(column).values_list(column, flat=True).distinct()[:20])
    names = dict(ProductMaster.objects.filter(code__in=codes).values_list('code', 'name')) if stage == 'item' else {}
    if stage == 'item':
        for code, details in (rows.filter(item__in=[code for code in codes if code not in names])
                              .order_by('item', 'pk').distinct('item').values_list('item', 'details')):
            names[code] = details.get('Description', '')
    return [{'label': f'{code} · {names[code]}' if names.get(code) else code,
             'values': {field: code}} for code in codes]


def match_report(branch, item, po='', *, shipment='', ops_type=''):
    store = None
    rows = WmosReportRow.objects.filter(item=item)
    if branch:
        store = find_report_store(branch)
        rows = rows.filter(store=store.number if store else store_number(branch))
    if po:
        rows = rows.filter(po=po)
    if shipment:
        rows = rows.filter(shipment=shipment)
    ops_choices = list(rows.exclude(ops_type='').order_by('ops_type').values_list('ops_type', flat=True).distinct()) if shipment else []
    if ops_type and ops_choices and ops_type.upper() not in {value.upper() for value in ops_choices}:
        return {'state': 'invalid_ops', 'ops_choices': ops_choices, 'quantities': {}}
    if not ops_type and len(ops_choices) > 1:
        return {'state': 'choose_ops', 'ops_choices': ops_choices, 'quantities': {}}
    if ops_type or len(ops_choices) == 1:
        ops_type = ops_type or ops_choices[0]
        rows = rows.filter(ops_type__iexact=ops_type)
    rows = list(rows.order_by('pk').values(
        'store', 'shipment', 'po', 'details', 'shipped_mu', 'shipped_cs', 'updated',
    )[:MAX_MATCH_ROWS + 1])
    if not rows:
        return {'state': 'missing', 'quantities': {}}
    combinations = {(row['store'], row['shipment'], row['po']) for row in rows}
    if len(rows) > MAX_MATCH_ROWS or len(combinations) > 1:
        return {'state': 'ambiguous', 'quantities': {}}

    quantities = {}
    if shipment:
        for column in ('shipped_mu', 'shipped_cs'):
            values = [row[column] for row in rows if row[column] is not None]
            quantities[f'wmos_{column}'] = sum(values) if values else None
    if not branch:
        return {'state': 'quantity_only', 'quantities': quantities, 'ops_type': ops_type}
    detail_values = {}
    for row in rows:
        for key, value in row['details'].items():
            if value:
                detail_values.setdefault(key, set()).add(value)
    details = {key: sorted(values) for key, values in detail_values.items()}
    product = ProductMaster.objects.filter(code__iexact=item).first()
    values = {
        'branch_name': (store.thai_name or store.name) if store else single_report_value(details, 'Store Name'),
        'item_name': product.name if product else single_report_value(details, 'Description'),
        'supplier': product.supplier if product and product.supplier else single_report_value(details, 'Sup Name'),
        'sup_code': single_report_value(details, 'Sup Code'),
    }
    if shipment:
        details[QUANTITY_BASIS] = [SUM_QUANTITY_BASIS]
    last_updated = max((row['updated'] for row in rows if row['updated'] is not None), default=None)
    return {'state': 'matched', 'count': len(rows), 'details': details, 'last_updated': last_updated,
            'quantities': quantities, 'ops_type': ops_type, 'values': values}


@login_required
@never_cache
@require_GET
def lookup(request):
    if not (request.user.has_perm('claims.add_claim') or request.user.has_perm('claims.change_claim')):
        raise PermissionDenied
    values = {key: request.GET.get(key, '').strip() for key in ('branch', 'item', 'po', 'shipment', 'ops_type')}
    stage = request.GET.get('stage', '')
    if stage in {'shipment', 'pot', 'item', 'ops'}:
        query = request.GET.get('q', '').strip()
        if len(query) > 60 or any(len(value) > 60 for value in values.values()):
            return JsonResponse({'results': []}, status=400)
        choices = report_choices(stage, values['branch'], values['shipment'], values['po'], query, item=values['item'])
        return JsonResponse({'results': choices})
    if any(len(value) > 60 for value in values.values()) or not values['item'] or not (values['branch'] or values['shipment']):
        return JsonResponse({'state': 'incomplete'}, status=400)
    return JsonResponse(match_report(**values))
