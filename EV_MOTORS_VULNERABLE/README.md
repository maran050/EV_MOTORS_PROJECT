# EV MOTORS — Vulnerable Training Edition (`EV_MOTORS_VULNERABLE`)

> **تنبيه:** هذه النسخة تحتوي على 9 ثغرات Business Logic مقصودة لأغراض التدريب على أمن التطبيقات واختبار الاختراق المحلي عبر `127.0.0.1` فقط.

## التثبيت والتشغيل على Kali Linux

```bash
cd EV_MOTORS_VULNERABLE
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 run.py --reset-db
uvicorn app.main:app --host 127.0.0.1 --port 8001
```

- الرابط المحلي: `http://127.0.0.1:8001`
- حساب المدير التجريبي: `admin` / `Admin@2026!` (2FA: `774411`)
- حساب التاجر (2FA): `dealer_mfa` / `Dealer@2026!` (2FA: `482910`)
- حساب العميل: `yusef` / `Customer@2026!`
- أكواد الخصم التجريبية: `EVWELCOME10`، `CLEAN20`

## إعادة تهيئة قاعدة البيانات بعد الاختبار

```bash
python3 run.py --reset-db
```

## تشغيل الاختبارات

```bash
python3 -m unittest discover -s tests -v
# أو عبر pytest:
pytest -v
```

راجع `VULNERABILITIES_GUIDE.md` لتفاصيل الثغرات التسع وخطوات اختبارها عبر Burp Suite.
