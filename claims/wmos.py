import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from zipfile import BadZipFile

from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.contrib import messages
from django.db import connection, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from python_calamine import CalamineError, CalamineWorkbook

from .master_data import (
    MAX_UPLOAD_BYTES, MAX_UPLOAD_MB, WorkbookError, cell_text,
    check_workbook_size, store_number, upload_result,
)
from .models import ProductMaster, StoreMaster, WmosImport, WmosReportRow
from .upload_progress import MANAGE_PERMISSION, start_background_import, track_upload, wants_background

logger = logging.getLogger(__name__)
READ_ERRORS = (ValueError, OSError, KeyError, BadZipFile, CalamineError)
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
    with CalamineWorkbook.from_object(upload) as book:
        names = {name.strip().casefold(): name for name in book.sheet_names}
        if 'manifest summary' not in names:
            raise WorkbookError('ไฟล์ต้องมีชีต Manifest summary')
        sheet = book.get_sheet_by_name(names['manifest summary'])
        # end is the zero-based index of the last row, which is the number of rows below the header.
        total = (sheet.end or (0, 0))[0]
        rows = iter(sheet.iter_rows())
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
            details = {header: text for index, header in detail_indexes.items() if (text := cell_text(row[index]))}
            batch.append(WmosReportRow(**values, details=details))
            if len(batch) == 2000:
                yield batch
                if update:
                    percentage = min(98, 4 + (94 * (line - 1) // total)) if total else 4
                    update(percentage, f'ตรวจและบันทึกถึงแถว {line - 1:,}')
                batch = []
        if batch:
            yield batch


def lock_report_rows():
    """Let one upload or clear change the report at a time; lookups can still read it."""
    with connection.cursor() as cursor:
        cursor.execute(f'LOCK TABLE {WmosReportRow._meta.db_table} IN SHARE ROW EXCLUSIVE MODE')


def remove_shipments(pairs):
    """Delete saved rows for these (store, shipment) pairs and return how many were removed."""
    if not pairs:
        return 0
    stores, shipments = zip(*pairs)
    table = WmosReportRow._meta.db_table
    with connection.cursor() as cursor:
        cursor.execute(
            f'DELETE FROM {table} WHERE (store, shipment) IN '
            '(SELECT * FROM unnest(%s::varchar[], %s::varchar[]))',
            [list(stores), list(shipments)],
        )
        return cursor.rowcount


@transaction.atomic
def merge_report(upload, user, update=None, filename=None):
    """Add a report to the saved rows.

    Each shipment of a store in the file replaces that store's saved rows for the shipment,
    so a newer report updates it and the same file uploaded twice adds nothing twice.
    Shipments that are not in the file stay as they were.
    """
    filename = filename or upload.name
    lock_report_rows()
    seen, count, removed = set(), 0, 0
    for batch in report_batches(upload, update):
        # Rows already added from this file must stay, so replace each shipment only once.
        pairs = {(row.store, row.shipment) for row in batch} - seen
        removed += remove_shipments(pairs)
        seen |= pairs
        WmosReportRow.objects.bulk_create(batch)
        count += len(batch)
    if not count:
        raise WorkbookError('ไม่พบข้อมูลในชีต Manifest summary')
    if update:
        update(99, 'กำลังยืนยันการบันทึก Report')
    entry = WmosImport.objects.create(
        filename=filename, uploaded_by=user, row_count=count, removed_count=removed,
        total_count=WmosReportRow.objects.count(),
    )
    logger.info('WMoS report merged from %s by %s: %s rows, %s replaced, %s saved',
                filename, user, count, removed, entry.total_count)
    return entry


def upload_message(entry):
    return f'อัปโหลด Report สำเร็จ {entry.row_count:,} แถว แทนที่ข้อมูลเดิม {entry.removed_count:,} แถว'


def import_report_file(path, filename, user, update):
    try:
        with open(path, 'rb') as report:
            entry = merge_report(report, user, update, filename=filename)
    except WorkbookError:
        raise
    except READ_ERRORS as error:
        raise WorkbookError(READ_ERROR_MESSAGE) from error
    return upload_message(entry)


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
            entry = merge_report(upload, request.user, update)
        except WorkbookError as error:
            error_message = str(error)
        except READ_ERRORS:
            error_message = READ_ERROR_MESSAGE
        else:
            update(100, 'บันทึก Report เรียบร้อย')
            return upload_result(request, upload_message(entry), success=True)
    return upload_result(request, error_message, success=False)


@login_required
@permission_required(MANAGE_PERMISSION, raise_exception=True)
@require_POST
def clear_report(request):
    """Delete every saved report row. Claims keep the WMoS values they saved."""
    with transaction.atomic():
        lock_report_rows()
        removed, _ = WmosReportRow.objects.all().delete()
        WmosImport.objects.create(action=WmosImport.CLEAR, uploaded_by=request.user, removed_count=removed)
    logger.info('WMoS report cleared by %s: %s rows', request.user, removed)
    messages.success(request, f'ล้างข้อมูล Report แล้ว {removed:,} แถว')
    return redirect('master_data')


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
