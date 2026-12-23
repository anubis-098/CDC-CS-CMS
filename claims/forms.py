import json
import re

from django import forms
from django.forms import BaseInlineFormSet, inlineformset_factory
from .document_numbers import canonical_number, find_claim
from .models import Claim, ClaimItem, claim_number_prefix
from .lookups import configure_lookup_widget, configure_lookup_widgets, exact_branch_suggestions
from .wmos import QUANTITY_BASIS, SUM_QUANTITY_BASIS, match_report, report_display_values, single_report_value


def allow_incomplete(fields):
    """Accept blank required fields; they stay marked and force the claim to 'processing'."""
    for field in fields.values():
        field.mandatory = field.required
        field.required = False


def blank_mandatory(fields, data):
    return [name for name, field in fields.items()
            if getattr(field, 'mandatory', False) and data.get(name) in (None, '')]


class ClaimForm(forms.ModelForm):
    document_number = forms.RegexField(regex=r'^[\w./-]+$', label='เลขที่เอกสาร', max_length=40, required=False,
                                     error_messages={'invalid': 'ใช้ตัวอักษร ตัวเลข จุด ขีดกลาง ขีดล่าง หรือ / โดยไม่เว้นวรรค'},
                                     widget=forms.TextInput(attrs={'autocomplete': 'off', 'aria-describedby': 'document-lookup-status'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(['document_number', *[name for name in self.fields if name != 'document_number']])
        if self.instance.pk:
            self.fields['document_number'].initial = self.instance.number
            self.fields['document_number'].disabled = True
        elif not self.is_bound:
            self.fields['document_number'].initial = claim_number_prefix()
        configure_lookup_widgets(self.fields, Claim)
        self.fields['branch_name'].widget.attrs['readonly'] = True
        self.fields['warehouse'].choices = [('', '-- เลือกคลัง --')] + [
            (value, label) for value, label in self.fields['warehouse'].choices if value
        ]
        if not self.instance.seal_status:
            self.fields['seal_status'].choices = [('', '— เลือก —'), *self.fields['seal_status'].choices]
        self.missing = []
        allow_incomplete(self.fields)

    def clean(self):
        data = super().clean()
        branch = data.get('branch')
        if self.instance.pk and 'branch' not in self.changed_data:
            data['branch_name'] = self.instance.branch_name
        else:
            matches = exact_branch_suggestions(branch) if branch else []
            data['branch_name'] = ''
            if len(matches) == 1:
                # A typed store code is saved as its Store No.
                data.update(matches[0]['values'])
        self.missing = blank_mandatory(self.fields, data)
        return data

    def clean_document_number(self):
        number = self.cleaned_data['document_number'].strip()
        if not self.instance.pk and number and not re.fullmatch(r'CLM-[0-9]{4}(?:0[1-9]|1[0-2])-[DF](?:0*[1-9][0-9]*)?', number):
            raise forms.ValidationError('ใช้รูปแบบ CLM-ปีเดือน-Dเลขลำดับ หรือ F สำหรับ Fresh เช่น CLM-202611-D001')
        if not self.instance.pk and number and find_claim(number):
            raise forms.ValidationError('เลขที่นี้มีอยู่แล้ว กรุณาโหลดเอกสารเดิมก่อนแก้ไข')
        return number if self.instance.pk else canonical_number(number)

    class Meta:
        model = Claim
        exclude = ['created_by', 'updated_by']
        widgets = {**{name: forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d') for name in ['document_date', 'received_date', 'paper_date']}, **{name: forms.TimeInput(attrs={'type': 'time'}) for name in ['received_time', 'paper_time']}, 'extra_info': forms.Textarea(attrs={'rows': 3})}


class ClaimItemForm(forms.ModelForm):
    OTHER_REASON = 'อื่น ๆ (โปรดระบุ)'
    OVER_REASON = 'สินค้าส่งเกิน'
    # Remarks to choose from, by reason; the page shows them as a dropdown in place of free text.
    REMARK_CHOICES = {
        OVER_REASON: (
            'สินค้าเกินไม่มีโหลด สาขารับ',
            'สินค้าเกินไม่มีโหลด สาขาไม่รับ',
            'สินค้าเกินจากโหลด สาขารับ',
            'สินค้าเกินจากโหลด สาขาไม่รับ',
        ),
    }
    reason = forms.ChoiceField(label='Reason', required=False, choices=(
        ('', 'เลือกเหตุผล'),
        ('สินค้าส่งขาด', 'สินค้าส่งขาด'),
        (OVER_REASON, OVER_REASON),
        ('สินค้าชำรุดจากการขนส่ง', 'สินค้าชำรุดจากการขนส่ง'),
        (OTHER_REASON, OTHER_REASON),
    ))
    # Shown from the saved report details; never typed in.
    lot = forms.CharField(label='Lot', required=False, disabled=True)
    seal_number = forms.CharField(label='Seal Number', required=False, disabled=True)
    sup_code = forms.CharField(label='Sup Code', required=False, disabled=True)
    wmos_keys = ('shipment_no', 'po_no', 'item_code')
    quantity_fields = ('wmos_shipped_mu', 'wmos_shipped_cs')

    def __init__(self, *args, branch='', branch_changed=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.branch = branch
        self.branch_changed = branch_changed
        self.had_wmos_details = bool(self.instance.wmos_details)
        self.wmos_quantity_verified = single_report_value(self.instance.wmos_details, QUANTITY_BASIS) == SUM_QUANTITY_BASIS
        self.wmos_snapshot_changed = False
        self.wmos_branch_name = ''
        self.initial.update(report_display_values(self.instance.wmos_details))
        self.fields['item_name'].required = False
        self.fields['wmos_shipped_mu'].disabled = True
        existing_reason = self.instance.reason
        if existing_reason and existing_reason not in dict(self.fields['reason'].choices):
            self.fields['reason'].choices = [*self.fields['reason'].choices, (existing_reason, existing_reason)]
        self.fields['reason'].widget.attrs['data-remark-choices'] = json.dumps(self.REMARK_CHOICES, ensure_ascii=False)
        if self.instance.wmos_details:
            for name in ('item_name', 'supplier'):
                self.fields[name].widget.attrs['readonly'] = True
        configure_lookup_widgets(self.fields, ClaimItem)
        for name in ('shipment_no', 'po_no'):
            configure_lookup_widget(self.fields[name], 'wmos', name)
        self.missing = []
        allow_incomplete(self.fields)

    def has_changed(self):
        return super().has_changed() or self.wmos_snapshot_changed or (self.branch_changed and self.had_wmos_details)

    def show_report_values(self, details):
        for name, value in report_display_values(details).items():
            # Validation has already cached each field's initial value, so replace that too.
            self.initial[name] = self[name].initial = value

    def clear_wmos_snapshot(self, data):
        self.instance.wmos_details = {}
        self.instance.wmos_last_updated = None
        self.instance.wmos_shipped_cs = None
        self.instance.wmos_ops_type = ''
        self.show_report_values({})
        for key in self.quantity_fields:
            data[key] = None

    def clean(self):
        data = super().clean()
        if data.get('DELETE'):
            return data
        missing = blank_mandatory(self.fields, data)
        reason, remark = data.get('reason'), data.get('remark') or ''
        if reason in (self.OTHER_REASON, *self.REMARK_CHOICES) and not remark:
            missing.append('remark')
        elif (reason in self.REMARK_CHOICES and remark not in self.REMARK_CHOICES[reason]
              and not (self.instance.pk and remark == self.instance.remark)):
            # A remark saved before the list existed may stay; a new one must come from the list.
            self.add_error('remark', 'เลือกหมายเหตุจากรายการ')
        changes = set(self.changed_data)
        wmos_changed = changes.intersection(self.wmos_keys) or self.branch_changed
        review_quantity = data.get('shipment_no') and not self.wmos_quantity_verified
        if self.branch and data.get('item_code') and (not self.instance.pk or wmos_changed or review_quantity):
            matched = match_report(
                self.branch, data['item_code'], data.get('po_no', ''),
                shipment=data.get('shipment_no', ''),
            )
            if matched['state'] == 'matched':
                for key in ('item_name', 'supplier'):
                    if matched['values'][key]:
                        data[key] = matched['values'][key]
                for key in self.quantity_fields:
                    data[key] = matched['quantities'].get(key)
                snapshot = {
                    'wmos_shipped_mu': data['wmos_shipped_mu'],
                    'wmos_shipped_cs': data['wmos_shipped_cs'],
                    'wmos_details': matched['details'],
                    'wmos_last_updated': matched['last_updated'],
                    'wmos_ops_type': matched['ops_type'],
                    'item_name': data.get('item_name'),
                    'supplier': data.get('supplier'),
                }
                self.wmos_snapshot_changed = any(
                    getattr(self.instance, key) != value for key, value in snapshot.items()
                )
                self.instance.wmos_shipped_cs = data['wmos_shipped_cs']
                self.instance.wmos_details = matched['details']
                self.instance.wmos_last_updated = matched['last_updated']
                self.instance.wmos_ops_type = matched['ops_type']
                self.show_report_values(matched['details'])
                self.wmos_branch_name = matched['values']['branch_name']
            elif not self.instance.pk or wmos_changed:
                self.clear_wmos_snapshot(data)
        elif wmos_changed:
            # Without a branch or item code the saved report details no longer apply.
            self.clear_wmos_snapshot(data)
        elif self.instance.wmos_details:
            data['item_name'] = self.instance.item_name
            data['supplier'] = self.instance.supplier
        if not data.get('item_name'):
            missing.append('item_name')
        self.missing = missing
        return data

    class Meta:
        model = ClaimItem
        fields = [
            'shipment_no', 'po_no', 'item_code', 'item_name', 'lot', 'seal_number', 'sup_code', 'supplier',
            'wmos_shipped_mu', 'st_claim', 'reason', 'remark',
        ]
        widgets = {
            'st_claim': forms.NumberInput(attrs={'placeholder': '0.000', 'min': '0', 'step': '0.001'}),
            'wmos_shipped_mu': forms.TextInput(),
        }
        labels = {'shipment_no': 'Shipment ID', 'po_no': 'POT No.'}


class ClaimItemFormSet(BaseInlineFormSet):
    def missing_count(self):
        """Blank required values in the rows being kept; having no row counts as one."""
        deleted = self.deleted_forms
        kept = [form for form in self.forms if form not in deleted and (form.instance.pk or form.has_changed())]
        return sum(len(form.missing) for form in kept) if kept else 1

    def clean(self):
        super().clean()
        if self.instance.pk:
            existing_ids = {item.pk for item in self.get_queryset()}
            submitted_ids = [form.instance.pk for form in self.initial_forms]
            if len(submitted_ids) != len(existing_ids) or set(submitted_ids) != existing_ids:
                raise forms.ValidationError('รายการสินค้าไม่ตรงกับเอกสาร กรุณาโหลดหน้าใหม่แล้วลองอีกครั้ง')


ItemFormSet = inlineformset_factory(Claim, ClaimItem, form=ClaimItemForm, formset=ClaimItemFormSet, fields=ClaimItemForm.Meta.fields, extra=0, min_num=1, max_num=15, validate_max=True, can_delete=True)
