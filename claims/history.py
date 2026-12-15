from datetime import date, datetime, time
from decimal import Decimal

from django.core.exceptions import FieldDoesNotExist
from django.utils import timezone

from .models import Claim, ClaimHistory, ClaimItem

SKIPPED_CLAIM_FIELDS = {'id', 'number', 'created_by', 'updated_by', 'created_at', 'updated_at', 'missing_count'}
CLAIM_FIELDS = [field.name for field in Claim._meta.concrete_fields if field.name not in SKIPPED_CLAIM_FIELDS]
ITEM_FIELDS = [
    'status', 'shipment_no', 'po_no', 'item_code', 'wmos_ops_type', 'item_name', 'supplier',
    'load', 'wmos_shipped_mu', 'st_claim', 'reason', 'remark',
]


def text(instance, name):
    field = instance._meta.get_field(name)
    value = getattr(instance, name)
    if field.choices and value:
        value = dict(field.flatchoices).get(value, value)
    if value is None:
        return ''
    if isinstance(value, Decimal):
        return format(value.normalize(), 'f')
    if isinstance(value, datetime):
        return timezone.localtime(value).strftime('%d/%m/%Y %H:%M')
    if isinstance(value, date):
        return value.strftime('%d/%m/%Y')
    if isinstance(value, time):
        return value.strftime('%H:%M')
    return str(value)


def snapshot(claim):
    """Capture readable values before a form changes the instances."""
    if not claim.pk:
        return {'claim': {}, 'items': {}}
    claim = Claim.objects.get(pk=claim.pk)
    return {
        'claim': {name: text(claim, name) for name in CLAIM_FIELDS},
        'items': {item.pk: {name: text(item, name) for name in ITEM_FIELDS} for item in claim.items.all()},
    }


def changes_since(before, claim):
    after = snapshot(claim)
    changes = [
        {'field': name, 'item': '', 'kind': 'changed', 'old': before['claim'].get(name, ''), 'new': value}
        for name, value in after['claim'].items() if before['claim'].get(name, '') != value
    ]
    for pk, values in after['items'].items():
        previous = before['items'].get(pk)
        if previous is None:
            changes.append({'field': 'item_code', 'item': values['item_code'], 'kind': 'added', 'old': '', 'new': values['item_code']})
            continue
        changes.extend(
            {'field': name, 'item': values['item_code'], 'kind': 'changed', 'old': previous[name], 'new': value}
            for name, value in values.items() if previous[name] != value
        )
    changes.extend(
        {'field': 'item_code', 'item': values['item_code'], 'kind': 'removed', 'old': values['item_code'], 'new': ''}
        for pk, values in before['items'].items() if pk not in after['items']
    )
    return changes


def record(claim, user, action, changes):
    if action == 'create' or changes:
        ClaimHistory.objects.create(claim=claim, user=user, action=action, changes=changes)


def entries(claim, limit=30):
    """History rows with field labels resolved for display."""
    rows = list(claim.history.select_related('user')[:limit])
    for row in rows:
        for change in row.changes:
            model = ClaimItem if change.get('item') else Claim
            try:
                change['label'] = str(model._meta.get_field(change['field']).verbose_name)
            except FieldDoesNotExist:
                change['label'] = change['field']
    return rows
