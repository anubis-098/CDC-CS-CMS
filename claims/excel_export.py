from copy import copy
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from itertools import islice
from pathlib import Path

from django.db.models.functions import Lower
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .csv_export import CLAIM_COLUMNS
from .master_data import store_number
from .models import ProductMaster, StoreMaster
from .wmos import single_report_value


REPORT_TEMPLATE = Path(__file__).with_name('report_template.xlsx')
REPORT_CONTENT_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
HEADER_ROWS = 5
DATA_STYLE_ROW = 6
STYLE_ATTRIBUTES = ('font', 'fill', 'border', 'alignment', 'number_format', 'protection')
DOCUMENT_SHEET = 'ข้อมูลเอกสาร'
DOCUMENT_COLUMNS = [*CLAIM_COLUMNS, ('item_count', 'จำนวนรายการสินค้า')]
NUMBER_FORMATS = {date: 'dd/mm/yyyy', datetime: 'dd/mm/yyyy hh:mm', time: 'hh:mm'}


def report_date(value):
    try:
        return date.fromisoformat(value.split()[0].split('T')[0]) if value else None
    except (IndexError, ValueError):
        return None


def report_number(value):
    try:
        number = Decimal(value.replace(',', ''))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def report_row(claim, item, store, product):
    branch = store.number if store else store_number(claim.branch)
    store_name = claim.branch_name or (store.thai_name or store.name if store else '')
    if item is None:
        return {2: claim.number, 3: branch, 4: store_name, 14: claim.seal_code,
                25: claim.plate, 26: claim.driver, 31: claim.created_by.username}

    def detail(column):
        return single_report_value(item.wmos_details, column)

    return {
        1: timezone.localtime(item.wmos_last_updated).date() if item.wmos_last_updated else None,
        2: claim.number,
        3: branch,
        4: store_name or detail('Store Name'),
        5: report_date(detail('Transfer Date')),
        6: item.shipment_no,
        7: detail('Receive ID'),
        8: detail('MBS order ID/ SIM ASN'),
        9: report_date(detail('Receive Date (NR)')),
        10: detail('Sup Code') or (product.supplier_code if product else ''),
        11: item.supplier or (product.supplier if product else '') or detail('Sup Name'),
        12: item.item_code,
        13: item.item_name or (product.name if product else '') or detail('Description'),
        14: detail('Seal Number') or claim.seal_code,
        15: item.wmos_shipped_mu if item.wmos_shipped_mu is not None else item.load,
        16: item.diff,
        17: report_number(detail('Transfer Qty')),
        18: report_number(detail('NR-Net Amt')),
        19: (product.category if product else '') or detail('Merch Type'),
        20: detail('Pallet Type'),
        21: (product.gtin_type if product else '') or detail('Gtin/Non Gtin'),
        22: item.reason,
        23: item.remark,
        24: detail('Investigate Note'),
        25: claim.plate,
        26: claim.driver,
        27: report_date(detail('Open Shipment Date')),
        28: detail('Shipment No'),
        29: detail('Shipment _ Remark'),
        30: detail('PO Type'),
        31: claim.created_by.username,
        32: detail('Store Type'),
    }


def styled_cell(sheet, source, value):
    cell = WriteOnlyCell(sheet, value=value)
    for name in STYLE_ATTRIBUTES:
        setattr(cell, name, copy(getattr(source, name)))
    return cell


def report_sheet(workbook):
    """Create a streaming sheet that copies the template's layout and header rows."""
    template = load_workbook(REPORT_TEMPLATE).active
    sheet = workbook.create_sheet(template.title)
    sheet.sheet_properties.tabColor = copy(template.sheet_properties.tabColor)
    sheet.sheet_view.zoomScale = template.sheet_view.zoomScale
    sheet.sheet_format = copy(template.sheet_format)
    for letter, dimension in template.column_dimensions.items():
        sheet.column_dimensions[letter].width = dimension.width
        sheet.column_dimensions[letter].hidden = dimension.hidden
    for number in range(1, HEADER_ROWS + 1):
        if template.row_dimensions[number].height:
            sheet.row_dimensions[number].height = template.row_dimensions[number].height
    columns = template.max_column
    header = [[styled_cell(sheet, template.cell(row, column), template.cell(row, column).value)
               for column in range(1, columns + 1)] for row in range(1, HEADER_ROWS + 1)]
    data_styles = [template.cell(DATA_STYLE_ROW, column) for column in range(1, columns + 1)]
    return sheet, header, data_styles


def report_value(value):
    if isinstance(value, str):
        # Plain strings stay text: write-only cells never treat them as formulas.
        return ILLEGAL_CHARACTERS_RE.sub('', value) or None
    return value


def data_cell(sheet, style, value):
    cell = styled_cell(sheet, style, report_value(value))
    if isinstance(cell.value, str):
        cell.data_type = 's'
    return cell


def user_label(user):
    full_name = user.get_full_name()
    return f'{user.username} ({full_name})' if full_name else user.username


def document_value(claim, name, items):
    if name == 'item_count':
        return len(items)
    value = getattr(claim, name)
    display = getattr(claim, f'get_{name}_display', None)
    if display:
        return display()
    if name in ('created_by', 'updated_by'):
        return user_label(value)
    if isinstance(value, datetime):
        # Excel has no time zones, so show Bangkok time as the column header says.
        return timezone.localtime(value).replace(tzinfo=None)
    return value


def document_sheet(workbook):
    """A sheet with every document's header fields, one row per document."""
    sheet = workbook.create_sheet(DOCUMENT_SHEET)
    sheet.freeze_panes = 'B2'
    for column, (name, label) in enumerate(DOCUMENT_COLUMNS, 1):
        sheet.column_dimensions[get_column_letter(column)].width = 32 if name == 'extra_info' else max(14, len(label) + 4)
    font, fill = Font(bold=True, color='FFFFFF'), PatternFill('solid', fgColor='006BB6')
    header = []
    for _, label in DOCUMENT_COLUMNS:
        cell = WriteOnlyCell(sheet, value=label)
        cell.font, cell.fill = font, fill
        header.append(cell)
    sheet.append(header)
    return sheet


def document_cells(sheet, claim, items):
    cells = []
    for name, _ in DOCUMENT_COLUMNS:
        cell = WriteOnlyCell(sheet, value=report_value(document_value(claim, name, items)))
        if isinstance(cell.value, str):
            cell.data_type = 's'
        elif type(cell.value) in NUMBER_FORMATS:
            cell.number_format = NUMBER_FORMATS[type(cell.value)]
        cells.append(cell)
    return cells


def write_report(output, claims):
    workbook = Workbook(write_only=True)
    sheet, header, data_styles = report_sheet(workbook)
    documents = document_sheet(workbook)
    document_rows = 1
    for row in header:
        sheet.append(row)
    last_row = HEADER_ROWS
    claims = iter(claims)
    while batch := list(islice(claims, 500)):
        codes = {claim.branch.lower() for claim in batch}
        numbers = {store_number(claim.branch) for claim in batch}
        store_codes = {store.code.lower(): store for store in
                       StoreMaster.objects.alias(lower_code=Lower('code')).filter(lower_code__in=codes)}
        store_numbers = StoreMaster.objects.in_bulk(numbers, field_name='number')
        items = [sorted(claim.items.all(), key=lambda item: item.pk) for claim in batch]
        product_codes = {item.item_code.lower() for group in items for item in group}
        products = {product.code.lower(): product for product in
                    ProductMaster.objects.alias(lower_code=Lower('code')).filter(lower_code__in=product_codes)}
        for claim, group in zip(batch, items):
            store = store_codes.get(claim.branch.lower()) or store_numbers.get(store_number(claim.branch))
            documents.append(document_cells(documents, claim, group))
            document_rows += 1
            for item in group or (None,):
                product = products.get(item.item_code.lower()) if item else None
                values = report_row(claim, item, store, product)
                sheet.append([data_cell(sheet, style, values.get(column))
                              for column, style in enumerate(data_styles, 1)])
                last_row += 1
    # Write-only sheets emit the filter after the rows, so the final range is known here.
    sheet.auto_filter.ref = f'A{HEADER_ROWS}:{get_column_letter(len(data_styles))}{last_row}'
    documents.auto_filter.ref = f'A1:{get_column_letter(len(DOCUMENT_COLUMNS))}{document_rows}'
    workbook.save(output)
