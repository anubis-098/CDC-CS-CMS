import uuid
from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

def claim_number_prefix():
    return f'CLM-{timezone.localdate():%Y%m}-D'

def claim_number():
    return f'CLM-{timezone.localdate():%d%m%Y}-{uuid.uuid4().hex[:12].upper()}'

WAREHOUSE_BU = {'CDC Dry': '890','CDC Fresh': '920', 'HDC': '894', 'WFDC': '847','MKO': '', 'FC': '', 'OTHER': ''}


class Claim(models.Model):
    STATUS = [('open', 'เปิดรายการ'), ('review', 'รอตรวจสอบ'), ('processing', 'กำลังดำเนินการ'), ('closed', 'ปิดรายการ'), ('cancelled', 'ยกเลิก')]
    # Statuses allowed while required values are missing.
    INCOMPLETE_STATUSES = ('processing', 'cancelled')
    number = models.CharField('เลขที่เอกสาร', max_length=40, unique=True, default=claim_number, editable=False)
    document_date = models.DateField('วันที่เอกสาร', default=timezone.localdate, null=True)
    status = models.CharField('สถานะ', max_length=20, choices=STATUS, default='open')
    received_date = models.DateField('Receipt Date', null=True, blank=True)
    received_time = models.TimeField('เวลาลงสินค้าเสร็จ', null=True, blank=True)
    branch = models.CharField('รหัสสาขา', max_length=30)
    branch_name = models.CharField('ชื่อสาขา', max_length=150, blank=True)
    paper_date = models.DateField('E-mail in Date', null=True, blank=True)
    paper_time = models.TimeField('E-mail in Time', null=True, blank=True)
    warehouse = models.CharField('คลังสินค้า', max_length=20, choices=[(code, f'{code} {bu}'.strip()) for code, bu in WAREHOUSE_BU.items()])
    approver = models.CharField('ชื่อผู้อนุมัติ (ข้อมูลอ้างอิง)', max_length=150, blank=True)
    carrier = models.CharField('บริษัทขนส่ง', max_length=150, blank=True)
    vehicle_code = models.CharField('รหัสรถ', max_length=50, blank=True)
    plate = models.CharField('ทะเบียนรถ', max_length=50, blank=True)
    vehicle_type = models.CharField('ประเภทรถ', max_length=50, blank=True)
    driver = models.CharField('พนักงานขับรถ', max_length=150, blank=True)
    seal_status = models.CharField('สภาพซีล', max_length=30, choices=[(x, x) for x in ['ปกติ', 'ชำรุด', 'ไม่มีซีล', 'ไม่เกี่ยวข้อง']], default='ปกติ')
    seal_code = models.CharField('รหัสซีล', max_length=50, blank=True)
    extra_info = models.TextField('ข้อมูลเพิ่มเติม', blank=True)
    # Required values still blank at the last form save; 0 means the claim is complete.
    missing_count = models.PositiveSmallIntegerField('ข้อมูลจำเป็นที่ยังขาด', default=0, editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_claims')
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='updated_claims')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['status', 'document_date'], name='claim_status_date_idx')]

    def __str__(self):
        return self.number


class ClaimItem(models.Model):
    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name='items')
    status = models.CharField('สถานะ', max_length=20, choices=Claim.STATUS, default='open')
    load_no = models.CharField('Load No.', max_length=60, blank=True)
    item_code = models.CharField('รหัสสินค้า', max_length=60)
    item_name = models.CharField('ชื่อสินค้า', max_length=200)
    supplier = models.CharField('Supplier', max_length=150, blank=True)
    shipment_no = models.CharField('Shipment No.', max_length=60, blank=True)
    po_no = models.CharField('PO No.', max_length=60, blank=True)
    load = models.DecimalField('Load', max_digits=14, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(Decimal('0'))])
    st_claim = models.DecimalField('ST QTY', max_digits=14, decimal_places=3, null=True, validators=[MinValueValidator(Decimal('0'))])
    wmos_last_updated = models.DateTimeField('Last Updated', null=True, blank=True)
    wmos_ops_type = models.CharField('OPS TYPE', max_length=30, blank=True)
    wmos_shipped_mu = models.DecimalField('Shipped QTY (MU)', max_digits=14, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(Decimal('0'))])
    wmos_shipped_cs = models.DecimalField('Shipped QTY (CS)', max_digits=14, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(Decimal('0'))])
    wmos_details = models.JSONField(blank=True, default=dict)
    reason = models.CharField('Reason', max_length=500, blank=True)
    remark = models.CharField('หมายเหตุ', max_length=500, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(load__gte=0, st_claim__gte=0), name='nonnegative_quantities')]

    @property
    def diff(self):
        if self.wmos_shipped_mu is None or self.st_claim is None:
            return None
        return self.wmos_shipped_mu - self.st_claim


class ClaimHistory(models.Model):
    ACTIONS = [('create', 'สร้างเอกสาร'), ('update', 'แก้ไขเอกสาร'), ('status', 'เปลี่ยนสถานะ')]
    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name='history')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='claim_history')
    action = models.CharField(max_length=20, choices=ACTIONS)
    # Each entry: {"field": name, "item": item code or "", "kind": "changed"|"added"|"removed", "old": text, "new": text}
    changes = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        indexes = [models.Index(fields=['claim', '-created_at'], name='claim_history_claim_idx')]


class StoreMaster(models.Model):
    number = models.CharField(max_length=30, unique=True)
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=150)
    thai_name = models.CharField(max_length=150, blank=True)


class ProductMaster(models.Model):
    code = models.CharField(max_length=60, unique=True)
    name = models.CharField(max_length=200)
    supplier = models.CharField(max_length=150, blank=True)
    category = models.CharField(max_length=100, blank=True, db_index=True)
    supplier_code = models.CharField(max_length=60, blank=True)
    gtin_type = models.CharField(max_length=60, blank=True)


class MasterImport(models.Model):
    filename = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField(auto_now=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    store_count = models.PositiveIntegerField()
    product_count = models.PositiveIntegerField()

    class Meta:
        permissions = [('manage_master_data', 'Can replace master data and WMoS reports')]



class DocumentReservation(models.Model):
    number = models.CharField(max_length=40, primary_key=True)
    owner = models.CharField(max_length=64)
    expires_at = models.DateTimeField(db_index=True)



class WmosReportRow(models.Model):
    shipment = models.CharField(max_length=60)
    po = models.CharField(max_length=60)
    store = models.CharField(max_length=30)
    item = models.CharField(max_length=60)
    updated = models.DateTimeField(null=True)
    ops_type = models.CharField(max_length=30, blank=True)
    shipped_mu = models.DecimalField(max_digits=14, decimal_places=3, null=True)
    shipped_cs = models.DecimalField(max_digits=14, decimal_places=3, null=True)
    details = models.JSONField()

    class Meta:
        indexes = [
            models.Index(fields=['store', 'item', 'po'], name='wmos_store_item_po'),
            models.Index(fields=['shipment', 'item'], name='wmos_shipment_item'),
        ]


class WmosImport(models.Model):
    """One entry per WMoS report upload or clear, newest first."""
    UPLOAD, CLEAR = 'upload', 'clear'
    action = models.CharField(max_length=10, choices=[(UPLOAD, 'อัปโหลด'), (CLEAR, 'ล้างข้อมูล')], default=UPLOAD)
    filename = models.CharField(max_length=255, blank=True)
    uploaded_at = models.DateTimeField(default=timezone.now, db_index=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    # Rows read from the file.
    row_count = models.PositiveIntegerField(default=0)
    # Saved rows removed: replaced by the file's shipments, or all rows when clearing.
    removed_count = models.PositiveIntegerField(default=0)
    # Rows saved after this entry.
    total_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-uploaded_at', '-pk']


class UserPreference(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='preference')
    # Background of required fields as "#rrggbb"; blank keeps the default theme color.
    required_color = models.CharField(max_length=7, blank=True)
    # Saved colors in slot order, each "#rrggbb".
    color_presets = models.JSONField(default=list, blank=True)
