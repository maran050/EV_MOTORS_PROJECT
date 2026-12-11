# EV MOTORS — Project Architecture & Documentation

## نظرة عامة
مشروع **EV MOTORS** هو منصة متكاملة لبيع السيارات الكهربائية بلغة Python (FastAPI + SQLAlchemy + SQLite + Jinja2 + Uvicorn)، مبني في نسختين متوازيتين:
- `EV_MOTORS_VULNERABLE/` (منفذ `8001`): نسخة تدريبية تحتوي على 9 ثغرات منطق أعمال (Business Logic) حقيقية وقابلة للاختبار عبر Burp Suite.
- `EV_MOTORS_SECURE/` (منفذ `8002`): نسخة محصّنة تعالج جميع الثغرات التسع على الخادم وتطبق جلسات خادم، CSRF، RBAC، ومعاملات آمنة.

## الصفحات المنفذة (15 صفحة أساسية + مسارات مساعدة)
1. Home (`/`)
2. Electric Cars (`/cars`)
3. Car Details (`/cars/{slug_or_id}`)
4. Compare Cars (`/compare`)
5. Search & Filters (`/search`)
6. Shopping Cart (`/cart`)
7. Checkout (`/checkout`)
8. Login (`/login` + `/login/verify-2fa`)
9. Register (`/register`)
10. Profile (`/profile` + `/forgot-password` + `/reset-password`)
11. My Orders (`/orders`)
12. Wishlist (`/wishlist`)
13. Contact Us (`/contact`)
14. About Us (`/about`)
15. Admin Dashboard (`/admin`)

## قاعدة البيانات (12 جدولاً أساسياً + جدول الجلسات في النسخة الآمنة)
- `users`, `categories`, `products`, `product_images`, `carts`, `cart_items`, `orders`, `order_items`, `payments`, `addresses`, `wishlists`, `audit_logs`
- وفي `EV_MOTORS_SECURE`: جدول `user_sessions` لإدارة الجلسات وحالات `mfa_pending` / `authenticated` على الخادم.

## الثغرات التسع المغطاة
1. Excessive trust in client-side controls
2. High-level logic vulnerability
3. Inconsistent security controls
4. Flawed enforcement of business rules
5. Low-level logic flaw
6. Inconsistent handling of exceptional input
7. Weak isolation on dual-use endpoint
8. Insufficient workflow validation
9. Authentication bypass via flawed state machine
