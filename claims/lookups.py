from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Max, Q
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .master_data import store_number
from .models import Claim, ClaimItem, ProductMaster, StoreMaster


# Suggest complete saved combinations rather than guessing a related value.
LOOKUP_GROUPS = {
    'branch': (Claim, ('branch', 'branch_name')),
    'approver': (Claim, ('approver',)),
    'vehicle': (Claim, ('vehicle_code', 'plate', 'vehicle_type', 'carrier')),
    'product': (ClaimItem, ('item_code', 'item_name', 'supplier')),
}


def display_number(store):
    """The Store No. as people write it: at least three digits."""
    return store.number.zfill(3)


def branch_number(value):
    """Return the Store No. for a store code or number; an unknown branch is returned unchanged."""
    store = StoreMaster.objects.filter(Q(code__iexact=value) | Q(number=store_number(value))).first() if value else None
    return display_number(store) if store else value


def master_suggestions(group, field, query, exact):
    match = 'iexact' if exact else 'istartswith'
    if group == 'branch':
        entries = StoreMaster.objects.all()
        if field == 'branch':
            condition = Q(**{f'code__{match}': query}) | Q(**{f'number__{match}': store_number(query)})
        else:
            condition = Q(name__istartswith=query) | Q(thai_name__istartswith=query)
        rows = entries.filter(condition).order_by('code')[:10]
        results = [
            {'label': f'{display_number(row)} · {row.code} · {row.name} · {row.thai_name}',
             'values': {'branch': display_number(row), 'branch_name': row.thai_name or row.name}}
            for row in rows
        ]
    else:
        entries = ProductMaster.objects.all()
        column = {'item_code': 'code', 'item_name': 'name', 'supplier': 'supplier'}[field]
        rows = entries.filter(**{f'{column}__{match}': query}).order_by('code')[:10]
        results = [
            {'label': ' · '.join(filter(None, (row.code, row.name, row.supplier))),
             'values': {'item_code': row.code, 'item_name': row.name, 'supplier': row.supplier}}
            for row in rows
        ]
    if exact or results or entries.exists():
        return results
    return None


def configure_lookup_widget(field, group, name):
    field.widget.attrs.update({
        'data-lookup-group': group,
        'data-lookup-field': name,
        'autocomplete': 'off',
        'role': 'combobox',
        'aria-autocomplete': 'list',
        'aria-expanded': 'false',
    })


def configure_lookup_widgets(fields, model):
    for group, (lookup_model, names) in LOOKUP_GROUPS.items():
        if lookup_model is model:
            for name in names:
                configure_lookup_widget(fields[name], group, name)


def exact_branch_suggestions(code):
    results = master_suggestions('branch', 'branch', code, exact=True)
    if results or StoreMaster.objects.exists():
        return results
    entry = (Claim.objects.filter(branch__iexact=code).exclude(branch_name='')
             .order_by('-updated_at', '-pk').values('branch', 'branch_name').first())
    return [{'label': f"{entry['branch']} · {entry['branch_name']}", 'values': entry}] if entry else []


@never_cache
@login_required
@require_GET
def suggestions(request):
    if not (request.user.has_perm('claims.add_claim') or request.user.has_perm('claims.change_claim')):
        raise PermissionDenied
    group = request.GET.get('group', '')
    if group not in LOOKUP_GROUPS:
        return JsonResponse({'error': 'Invalid lookup group'}, status=400)
    model, fields = LOOKUP_GROUPS[group]
    field = request.GET.get('field', '')
    if field not in fields:
        return JsonResponse({'error': 'Invalid lookup field'}, status=400)
    query = request.GET.get('q', '').strip()
    exact = request.GET.get('exact') == '1'
    if exact:
        if (group, field) not in {('branch', 'branch'), ('product', 'item_code')} or not 1 <= len(query) <= 60:
            return JsonResponse({'results': []})
        results = exact_branch_suggestions(query) if group == 'branch' else master_suggestions(group, field, query, exact=True)
        return JsonResponse({'results': results})
    if not 2 <= len(query) <= 200:
        return JsonResponse({'results': []})
    if group in {'branch', 'product'}:
        results = master_suggestions(group, field, query, exact=False)
        if results is not None:
            return JsonResponse({'results': results})
    # Records are already persisted atomically by the claim form. Existing data
    # and future successful saves immediately participate; drafts never do.
    updated = 'updated_at' if model is Claim else 'claim__updated_at'
    rows = (model.objects.filter(**{f'{field}__istartswith': query})
            .exclude(**{fields[0]: ''})
            .order_by().values(*fields).annotate(last_used=Max(updated))
            .order_by('-last_used', *fields)[:10])
    results = []
    for row in rows:
        values = {name: row[name] for name in fields}
        results.append({'label': ' · '.join(value for value in values.values() if value), 'values': values})
    return JsonResponse({'results': results})
