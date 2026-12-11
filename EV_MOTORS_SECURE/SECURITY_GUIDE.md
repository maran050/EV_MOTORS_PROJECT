# دليل الحماية والمعالجة الأمنية — EV_MOTORS_SECURE

توضح هذه الوثيقة كيفية معالجة جميع ثغرات **Business Logic** التسع في النسخة الآمنة `EV_MOTORS_SECURE`، مع مقارنة مباشرة بين المنطق الضعيف والمنطق المحمي.

---

## ملخص المقارنة الهندسية

| # | الثغرة | المنطق الضعيف (`VULNERABLE`) | المعالجة الأمنية (`SECURE`) |
| :-: | :--- | :--- | :--- |
| 1 | Excessive trust in client-side controls | قبول `unit_price` و`shipping_fee` من JSON/Form | تجاهل قيم العميل وحساب الأسعار من `Product.price` على الخادم باستخدام `Decimal` |
| 2 | High-level logic vulnerability | التحقق من `quantity > stock` فقط دون رفض السالب | تقييد `quantity` عبر Pydantic (`ge=1, le=20`) وفحص المخزون في الخادم |
| 3 | Inconsistent security controls | فحص `@evmotors.local` في التسجيل دون تحديث الملف، واعتماد النطاق في `/admin` | حصر الصلاحية بـ `user.role == "admin"` وتوحيد `normalize_and_validate_email` في كل المسارات |
| 4 | Flawed enforcement of business rules | مقارنة `last_coupon_code` فقط مما يسمح بالتناوب بين كوبونين | السماح بكوبون واحد فقط لكل سلة وحسابه على المجموع الأساسي |
| 5 | Low-level logic flaw | استخدام `to_int32` بالسنتات (Integer Wraparound) | استخدام `Decimal` بدقة غير محدودة وتقييد الكمية القصوى بـ `20` |
| 6 | Inconsistent handling of exceptional input | فحص البريد ثم قصّه `[:24]` بعد التحقق | منع القص تماماً، فرض حد أقصى `120`، والتحقق الصارم بعد التطبيع |
| 7 | Weak isolation on dual-use endpoint | دمج تغيير كلمة مرور المستخدم وإعادة تعيين المدير في مسار واحد بدون فحص الدور | عزل `POST /api/auth/change-password` للمستخدم الحالي فقط وفصل `POST /api/admin/users/{id}/reset-password` للمدير |
| 8 | Insufficient workflow validation | تأكيد الطلب من `/confirm` دون التحقق من حالة الدفع | التحقق من `order.status == "paid"` ووجود سجل `Payment` مطابق قبل التأكيد وخصم المخزون |
| 9 | Authentication bypass via flawed state machine | إصدار جلسة صالحة في الخطوة 1 قبل إتمام 2FA | فصل `preauth` cookie (`state="mfa_pending"`) عن `session` cookie (`state="authenticated"`) وتدوير الرمز بعد 2FA |

---

## طبقات الدفاع الإضافية في النسخة الآمنة

1. **إدارة الجلسات على الخادم (`user_sessions`):**
   - تخزين بصمة `SHA-256` لرمز جلسة عشوائي (`secrets.token_urlsafe(32)`) في قاعدة البيانات مع تاريخ انتهاء صلاحية، وخصائص `HttpOnly` و`SameSite=Lax`.
2. **الحماية من تزوير الطلبات (`CSRF Protection`):**
   - ربط `csrf_token` فريد بكل جلسة والتحقق منه في جميع الطلبات المغيّرة للحالة عبر `X-CSRF-Token` أو الحقل المخفي في النماذج.
3. **ترويسات الأمان (`Security Headers Middleware`):**
   - فرض `X-Content-Type-Options: nosniff`، `X-Frame-Options: DENY`، `Referrer-Policy`، و`Content-Security-Policy`.
4. **التسجيل الأمني (`AuditLog`):**
   - تسجيل محاولات الدخول الفاشلة، محاولات الوصول غير المصرح بها للإدارة، تجاوز تسلسل الطلبات، وتغييرات كلمات المرور مع مستوى الخطورة (`severity`).
