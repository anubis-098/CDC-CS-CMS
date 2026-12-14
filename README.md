# CDC Claim Management System

โครงเว็บ Python + PostgreSQL สำหรับงาน Claim Dry อ้างอิงต้นแบบ `docs/ui-prototype.html` โดยเก็บต้นฉบับไว้ครบ ใช้สีน้ำเงิน #006BB6 แดง #ED1C24 ส้ม #F7941D และ Google Fonts **Sarabun** ตัวอักษรแบรนด์เป็นข้อความ ยังไม่ใช่ไฟล์โลโก้ทางการ

## เริ่มใช้งาน

ติดตั้ง Docker Desktop พร้อม Docker Compose ก่อน จาก PowerShell ในโฟลเดอร์โปรเจกต์:

```powershell
Copy-Item .env.example .env
# แก้ DJANGO_SECRET_KEY และ POSTGRES_PASSWORD ใน .env
docker compose up --build -d
docker compose exec web python manage.py createsuperuser
```

เปิด https://localhost:8086 แล้วใช้บัญชีที่สร้าง (HTTPS ผ่าน Caddy ใน Docker ใช้ใบรับรองจาก CA ภายในของ Caddy ครั้งแรก browser จะเตือนจนกว่าจะติดตั้ง root certificate ตาม [docs/deploy.md](docs/deploy.md)) ระบบจะ migrate ฐานข้อมูลก่อนเริ่ม web และไม่สร้างบัญชีหรือข้อมูลตัวอย่างโดยอัตโนมัติ ฐานข้อมูลอยู่ใน volume `postgres_data` ไม่เปิดพอร์ต PostgreSQL สู่ภายนอก ค่าเริ่มต้นของเว็บผูกกับ localhost

## หน้าจอและขอบเขตที่ทำแล้ว

- หมวด 01 มีเลขที่เอกสารให้กรอกเอง (เว้นว่างเพื่อสร้างเลขอัตโนมัติ) เมื่อกรอกเลขเดิมแล้วออกจากช่องหรือกดโหลด จะเปิดฟอร์มแก้ไขพร้อมสินค้าทั้งหมด การบันทึกอัปเดตเอกสารเดิมและผู้แก้ไข/เวลาแก้ไขล่าสุด โดยคงผู้สร้างและวันสร้างเดิม หน้าพิมพ์แสดงเวลาแก้ไขถึงวินาที หาก POST เลขซ้ำจากหน้าใหม่โดยยังไม่ได้โหลด ระบบจะโหลดเอกสารเดิมให้ตรวจและกดบันทึกอีกครั้งเพื่อไม่ให้ข้อมูลเดิมถูกแทนที่ด้วยฟอร์มว่าง

- ฟอร์มเคลมมี autocomplete หลังพิมพ์ 2 ตัวอักษร ค้นจากต้นรหัส/ชื่อและเลือกเติมค่าคู่กัน: แผนก, สาขา, ผู้แจ้ง–ตำแหน่ง, ผู้อนุมัติ–ตำแหน่ง, รหัสรถ–ทะเบียน–ประเภทรถ–บริษัทขนส่ง และรหัสสินค้า–ชื่อ–Supplier รองรับคลิกหรือปุ่มลูกศร/Enter และ Escape เพื่อปิด
- รายการแนะนำมาจากข้อมูลใน Claim/ClaimItem ที่บันทึกสำเร็จแล้ว ใช้ข้อมูลเก่าได้โดยไม่ต้อง migrate เพิ่ม ไม่เก็บร่างที่ยังไม่บันทึก แสดงไม่เกิน 10 คู่ค่าที่ไม่ซ้ำ เรียงตามใช้งานล่าสุด หากแก้ไข/ลบข้อมูลเดิม คำแนะนำจะสะท้อนข้อมูลที่ยังมีในเอกสารปัจจุบัน ไม่ใช่ทะเบียน master แยกต่างหาก API นี้เข้าถึงได้เฉพาะผู้มีสิทธิ์สร้างหรือแก้ไขเคลม สำหรับสาขาและสินค้า ระบบใช้ข้อมูลจากไฟล์ Excel หลังนำเข้า

- `/manage/master-data/` จัดการฐานข้อมูลสาขาและสินค้า ผู้มีสิทธิ์สร้างเคลมเปิดดูและค้นหาได้ ส่วนการอัปโหลด Excel `.xlsb` หรือ `.xlsx` ที่มีชีต Store Master และ Item Master ทำได้เฉพาะ Supervisor/Administrator (สิทธิ์ `claims.manage_master_data`) การนำเข้าทำงานเบื้องหลังและหน้าจอแสดงความคืบหน้าจนเสร็จ ระบบตรวจทั้งสองชีตก่อนแทนที่ข้อมูลชุดเดิมพร้อมกัน เอกสารเคลมที่บันทึกไว้ยังเก็บข้อความเดิม เมื่อกรอกรหัสสินค้า หรือรหัส/เลขสาขาแล้วออกจากช่อง ระบบเติมข้อมูลคู่กันจากฐานข้อมูลล่าสุด

- ปุ่มอัปโหลด Report (เฉพาะ Supervisor/Administrator) ในหน้าจัดการฐานข้อมูลรับไฟล์ Manhattan WMoS `.xlsx` ชีต Manifest summary และแทนที่รายงานชุดเดิมเมื่ออัปโหลดสำเร็จ ช่องสีฟ้าในฟอร์มเคลมเป็นข้อมูลที่ผู้ใช้กรอกเอง ใช้เลขสาขาและ Item ค้นหา และระบุ POT No. เพื่อจำกัดผลลัพธ์เมื่อพบหลายชุด รายละเอียดจากรายงานที่ตรงกันจะถูกเก็บไว้กับรายการเคลม

- `/manage/accounts/` จัดการบัญชี เฉพาะ Administrator และ Supervisor (ทั้งสองใช้ `is_superuser`) รวมบัญชี superuser เดิม สร้าง/แก้ไขชื่อผู้ใช้ ชื่อ อีเมล ตั้งรหัสผ่าน กำหนด Role และปิด/เปิดบัญชี การปิดบัญชีจะทำให้เข้าระบบไม่ได้
- Role: Administrator จัดการทั้งหมด; Supervisor มีสิทธิ์เท่ากับ Administrator; Officer ดู/สร้าง/แก้ไขเคลม พิมพ์และส่งออก และดูฐานข้อมูลอ้างอิงได้แต่อัปโหลดแทนที่ไม่ได้; Viewer ดู/พิมพ์/ส่งออก เมนูบัญชีและ endpoint ทั้ง GET/POST รวมหน้าจัดการ User/Group ใน Django Admin จำกัดเฉพาะ Administrator และ Supervisor ส่วนปุ่ม “จัดการระบบ” แสดงเฉพาะ Administrator
- บันทึกบัญชีผ่านหน้าใหม่นี้จะใช้ Role แทน group และ direct permission เดิมทั้งหมด บัญชีเก่าที่ไม่มี Role แสดงว่า “ยังไม่ได้กำหนด Role” จนกว่า Administrator จะเลือกและบันทึก ไม่เปลี่ยนสิทธิ์บัญชีเก่าโดยอัตโนมัติ เว้นรหัสผ่านทั้งสองช่องเพื่อคงรหัสผ่านเดิม

- `/` เปลี่ยนเส้นทางไป `/claims/` ซึ่งเป็นหน้าแรกหลังเข้าสู่ระบบ
- `/claims/` ค้นหาด้วยเลขเอกสาร สาขา ผู้แจ้ง กรองสถานะ แบ่งหน้า และ Export Excel ตามตัวกรอง
- `/claims/new/` สร้างเคลม แยกข้อมูลเอกสาร การเคลม ขนส่ง และรายการสินค้า
- `/claims/<id>/` แก้ไข เพิ่ม/ลบรายการสินค้า พิมพ์ผ่าน browser แสดงผู้แก้ไขล่าสุด และ “ประวัติการแก้ไข” (ใคร เมื่อไร ช่องใด ค่าเดิม → ค่าใหม่ รวมการเปลี่ยนสถานะและเพิ่ม/ลบสินค้า)
- `/accounts/login/` เข้าสู่ระบบ ใช้ session และ CSRF ของ Django ล็อกชื่อผู้ใช้ชั่วคราวเมื่อกรอกรหัสผิดติดกัน (ค่าเริ่มต้น 5 ครั้ง / 15 นาที) และ session หมดอายุใน 12 ชั่วโมง
- `/admin/` จัดการผู้ใช้ กลุ่ม สิทธิ์ และเอกสาร สำหรับ staff

คงฟิลด์จากตัวอย่าง รวมสถานะสินค้า Supplier, PO และ Reason, วันที่/เวลารับสินค้าและเอกสาร จำนวนใช้ Decimal 3 ตำแหน่ง ค่า Diff คำนวณจาก Shipped QTY (MU) − ST claim ฝั่งเซิร์ฟเวอร์ เลขเอกสารใหม่ใช้ CLM-YYYYMM-D1 โดยเริ่มเลขลำดับที่ 1 แยกตามเดือนและประเภท D (Dry) หรือ F (Fresh) บันทึกหัวเอกสารและรายการสินค้าใน transaction เดียว ต้องมีสินค้า 1–15 รายการ

สิทธิ์เริ่มต้น: ผู้ใช้ต้องได้รับ `view_claim` เพื่อดูภาพรวม/รายการ/ส่งออก, `add_claim` เพื่อสร้าง, `change_claim` เพื่อแก้ไขหัวเอกสารและสินค้าภายในเอกสาร ผู้ใช้ที่ได้สิทธิ์จะเข้าถึงทุกสาขา การแยกสิทธิ์ตามสาขายังไม่ได้ทำ การเปิดหน้าแก้ไขต้องมี `change_claim` บัญชี superuser ใช้ตรวจสอบทุกหน้าได้

## ไลบรารีที่เลือก

| ส่วน | เครื่องมือ | เหตุผล |
| --- | --- | --- |
| Backend | Django 5.2 LTS | ORM, Forms, migrations, auth, permissions และ admin ในชุดเดียว |
| Database | PostgreSQL 17 + psycopg 3 | ข้อมูลสัมพันธ์ transaction และ Decimal |
| Frontend | Django Templates + CSS + JavaScript | โครงสร้างเรียบง่าย ไม่ต้องดูแล Node build ในการรันระบบ |
| HTTP server | Gunicorn | รัน Django ใน container |
| Static assets | WhiteNoise | เสิร์ฟ CSS/JS เมื่อ DEBUG=0 |
| Font | Sarabun / Google Fonts | อ่านภาษาไทยได้ชัดเจน มี fallback sans-serif เมื่อไม่มีอินเทอร์เน็ต |

ไลบรารีสำหรับระยะถัดไป: Django REST Framework เมื่อจำเป็นต้องเปิด API, openpyxl สำหรับ Excel .xlsx, Celery + Redis เมื่อต้องมีงานเบื้องหลัง ชุดนี้ยังไม่ติดตั้งส่วนที่ยังไม่มีการใช้งานจริง requirements จำกัด major/minor แต่ยังไม่ใช่ lockfile ควร lock เวอร์ชันหลังทดสอบในสภาพแวดล้อมที่จะ deploy

อ้างอิง: [Django 5.2](https://docs.djangoproject.com/en/5.2/releases/5.2/), [Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/)

## โครงสร้าง

```text
config/                  Django settings, URL routing, WSGI
claims/
  models.py              Claim, ClaimItem, ClaimHistory และข้อมูลอ้างอิง
  forms.py               แบบฟอร์มและ inline formset
  views.py               Dashboard, search, create/edit, Excel/CSV
  history.py             บันทึกและแสดงประวัติการแก้ไขเคลม
  login_throttle.py      จำกัดการเข้าสู่ระบบผิดซ้ำ
  upload_progress.py     ความคืบหน้าและการนำเข้าไฟล์เบื้องหลัง
  admin.py               หน้าจัดการหลังบ้าน
  migrations/            โครงสร้างฐานข้อมูล
  test_*.py, tests.py    tests ของสิทธิ์ ข้อมูล และหน้าจอ
templates/               Layout, Dashboard, list, form, login
static/                  CJ-inspired CSS และ dynamic item rows
Dockerfile               Python application image
compose.yaml             db → migration job → web → https (Caddy, พอร์ต 8086)
deploy/Caddyfile         ตั้งค่า HTTPS reverse proxy
.env.example             ตัวอย่าง environment configuration
scripts/                 สำรองและกู้คืนฐานข้อมูล (backup.sh, restore.sh, backup.ps1)
.github/workflows/       CI รัน tests บน PostgreSQL ทุก push/PR
docs/architecture.md     โครงสร้างระบบและแผนพัฒนาต่อ
docs/ui-prototype.html   ต้นแบบหน้าจอเดิม
```

## ตรวจสอบ

```powershell
docker compose config --quiet
docker compose exec web python manage.py check
docker compose exec web python manage.py makemigrations --check --dry-run
docker compose exec web python manage.py test
```

GitHub Actions (`.github/workflows/tests.yml`) รันคำสั่ง check, makemigrations --check และ tests ทุกครั้งที่ push หรือเปิด pull request

ไฟล์ Excel จริงสำหรับทดสอบในเครื่องให้วางใน `example/` ซึ่งอยู่ใน `.gitignore` ห้ามนำข้อมูลจริงขึ้น GitHub

## ขอบเขตระยะต่อไป

นี่เป็นโครงระบบเริ่มต้น ยังไม่มีขั้นอนุมัติบังคับตามบทบาท: ช่องผู้อนุมัติเป็นข้อมูลอ้างอิงและผู้มีสิทธิ์แก้ไขเลือกสถานะได้ ยังไม่มีไฟล์แนบหรืออีเมลแจ้งเตือน รายงาน Excel ใช้ชีต Night Run Complete ตามไฟล์ตัวอย่าง หนึ่งสินค้าต่อหนึ่งแถว พร้อมแหล่งข้อมูลในแถว 4 และหัวตารางในแถว 5 ช่องที่ยังไม่มีข้อมูลตรงกับรายงานจะเว้นว่าง อัปโหลด Master Data อีกครั้งหลัง migrate เพื่อเติมรหัส Supplier และ GTIN/Non-GTIN จาก Item Master ที่มีคอลัมน์เหล่านี้

Docker Compose เปิดเว็บผ่าน HTTPS ที่พอร์ต 8086 โดย Caddy (service `https`) และตั้ง `DJANGO_HTTPS=1` ให้ cookie เป็นแบบ secure อัตโนมัติ ก่อนเปิดใช้งานผ่านเครือข่ายจริง ให้กำหนด `HTTPS_SITES`/`DJANGO_ALLOWED_HOSTS` และนโยบายสิทธิ์ตามสาขา สำรองฐานข้อมูลด้วย `scripts/backup.sh` และทดสอบกู้คืนด้วย `scripts/restore.sh` (ดู [docs/deploy.md](docs/deploy.md)) ไม่ใช้ `docker compose down -v` หากต้องการเก็บฐานข้อมูล


## ใช้งานหลาย client

ดู [คู่มือใช้งานหลาย client และป้องกันข้อมูลชน](docs/multi-client.md) ระบบตรวจ version และ lock เอกสารก่อนบันทึก เอกสารที่ถูกแก้ไปแล้วจะไม่ถูกบันทึกทับจากฟอร์มเก่า
