# EV MOTORS — Hardened Secure Edition (`EV_MOTORS_SECURE`)

النسخة الآمنة والمحمية من منصة **EV MOTORS** لبيع السيارات الكهربائية، مطابقة للنسخة التدريبية في التصميم والوظائف والـ APIs مع معالجة كاملة للثغرات التسع.

## التثبيت والتشغيل على Kali Linux

```bash
cd EV_MOTORS_SECURE
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 run.py --reset-db
uvicorn app.main:app --host 127.0.0.1 --port 8002
```

- الرابط المحلي: `http://127.0.0.1:8002`
- حساب المدير التجريبي: `admin` / `Admin@2026!` (2FA: `774411`)
- حساب التاجر (2FA): `dealer_mfa` / `Dealer@2026!` (2FA: `482910`)
- حساب العميل: `yusef` / `Customer@2026!`

## تشغيل الاختبارات الأمنية

```bash
python3 -m unittest discover -s tests -v
# أو عبر pytest:
pytest -v
```

راجع `SECURITY_GUIDE.md` لمعرفة تفاصيل كل معالجة أمنية.
