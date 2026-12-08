from datetime import date
from decimal import Decimal, InvalidOperation
from itertools import islice
from pathlib import Path

from django.db.models.functions import Lower
from django.utils import timezone
from openpyxl import load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from .master_data import store_number
from .models import ProductMaster, StoreMaster
from .wmos import single_report_value


REPORT_TEMPLATE = Path(__file__).with_name('report_template.xlsx')
REPORT_CONTENT_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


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


def write_report(output, claims):
    workbook = load_workbook(REPORT_TEMPLATE)
    sheet = workbook.active
    row_styles = [cell._style for cell in sheet[6]]
    row = 5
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
            for item in group or (None,):
                product = products.get(item.item_code.lower()) if item else None
                values = report_row(claim, item, store, product)
                row += 1
                for column, style in enumerate(row_styles, 1):
                    cell = sheet.cell(row, column)
                    cell._style = style
                    value = values.get(column)
                    if isinstance(value, str):
                        cell.value = ILLEGAL_CHARACTERS_RE.sub('', value) or None
                        if cell.value is not None:
                            cell.data_type = 's'
                    else:
                        cell.value = value
    sheet.auto_filter.ref = f'A5:AF{row}'
    workbook.save(output)
