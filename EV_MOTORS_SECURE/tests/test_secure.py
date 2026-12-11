import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from app.main import app
from database.seed import reset_database


class TestSecureEVStore(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.client = TestClient(app)

    def _get_csrf(self):
        r = self.client.get("/profile")
        m = re.search(r'<meta name="csrf-token" content="([^"]+)"', r.text)
        return m.group(1) if m else ""

    def _login_customer(self, username="yusef", password="Customer@2026!"):
        r = self.client.post("/login", data={"username": username, "password": password}, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        return self._get_csrf()

    def test_00_core_pages_and_security_headers(self):
        for p in ["/", "/cars", "/cars/tesla-model-s-plaid", "/compare", "/search", "/cart", "/login", "/register", "/wishlist", "/contact", "/about"]:
            resp = self.client.get(p)
            self.assertEqual(resp.status_code, 200, f"Failed on {p}")
            self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
            self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")

    def test_01_blocks_client_side_price_and_shipping_tampering(self):
        csrf = self._login_customer()
        r = self.client.post(
            "/api/cart/add",
            headers={"X-CSRF-Token": csrf},
            json={"product_id": 1, "quantity": 1, "unit_price": 1.0},
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["subtotal"], 99990.0)

        ship = self.client.post(
            "/api/checkout/shipping",
            headers={"X-CSRF-Token": csrf},
            json={
                "full_name": "Yusef",
                "street": "100 EV Way",
                "city": "Austin",
                "country": "USA",
                "postal_code": "78701",
                "phone": "555-0100",
                "shipping_fee": 0.0,
            },
        )
        self.assertEqual(ship.status_code, 200)
        # 99990 + 5% tax (4999.5) + 450 shipping = 105439.5
        self.assertEqual(ship.json()["total_amount"], 105439.5)

    def test_02_rejects_negative_quantities(self):
        csrf = self._login_customer()
        r_add = self.client.post(
            "/api/cart/add",
            headers={"X-CSRF-Token": csrf},
            json={"product_id": 8, "quantity": -5},
        )
        self.assertEqual(r_add.status_code, 422)

        self.client.post("/api/cart/add", headers={"X-CSRF-Token": csrf}, json={"product_id": 8, "quantity": 1})
        r_upd = self.client.post(
            "/api/cart/update",
            headers={"X-CSRF-Token": csrf},
            json={"product_id": 8, "quantity": -2},
        )
        self.assertEqual(r_upd.status_code, 422)

    def test_03_consistent_controls_blocks_admin_escalation(self):
        self.client.post(
            "/register",
            data={
                "username": "secure_user",
                "email": "secure_user@example.com",
                "password": "Password123!",
                "full_name": "Secure User",
            },
            follow_redirects=False,
        )
        csrf = self._get_csrf()
        r_upd = self.client.post(
            "/api/profile/update",
            headers={"X-CSRF-Token": csrf},
            json={"email": "attacker@evmotors.local"},
        )
        self.assertEqual(r_upd.status_code, 400)

        r_adm = self.client.get("/api/admin/overview")
        self.assertEqual(r_adm.status_code, 403)

    def test_04_blocks_coupon_stacking(self):
        csrf = self._login_customer()
        self.client.post("/api/cart/add", headers={"X-CSRF-Token": csrf}, json={"product_id": 1, "quantity": 1})
        r1 = self.client.post("/api/cart/apply-coupon", headers={"X-CSRF-Token": csrf}, json={"code": "EVWELCOME10"})
        self.assertEqual(r1.status_code, 200)
        r2 = self.client.post("/api/cart/apply-coupon", headers={"X-CSRF-Token": csrf}, json={"code": "CLEAN20"})
        self.assertEqual(r2.status_code, 400)

    def test_05_blocks_integer_overflow_quantities(self):
        csrf = self._login_customer()
        r = self.client.post(
            "/api/cart/add",
            headers={"X-CSRF-Token": csrf},
            json={"product_id": 9, "quantity": 42851},
        )
        self.assertEqual(r.status_code, 422)

    def test_06_blocks_email_truncation_and_exceptional_input(self):
        r = self.client.post(
            "/api/auth/register",
            json={
                "username": "vip_attempt",
                "email": "vipcorp@evmotors-vip.com.evil.com",
                "password": "Password123!",
                "full_name": "VIP Attempt",
            },
        )
        self.assertEqual(r.status_code, 200)
        # Never truncated to @evmotors-vip.com
        self.assertEqual(r.json()["email"], "vipcorp@evmotors-vip.com.evil.com")

        r_bad = self.client.post(
            "/api/auth/register",
            json={
                "username": "bad_email_len",
                "email": ("a" * 130) + "@example.com",
                "password": "Password123!",
                "full_name": "Too Long",
            },
        )
        self.assertEqual(r_bad.status_code, 400)

    def test_07_isolates_password_change_and_requires_current_password(self):
        csrf = self._login_customer()
        r_no_cur = self.client.post(
            "/api/auth/change-password",
            headers={"X-CSRF-Token": csrf},
            json={"username": "admin", "new_password": "NewPassword123!"},
        )
        self.assertEqual(r_no_cur.status_code, 422)

        r_wrong = self.client.post(
            "/api/auth/change-password",
            headers={"X-CSRF-Token": csrf},
            json={"current_password": "WrongPassword", "new_password": "NewPassword123!"},
        )
        self.assertEqual(r_wrong.status_code, 400)

        r_adm_reset = self.client.post(
            "/api/admin/users/1/reset-password",
            headers={"X-CSRF-Token": csrf},
            json={"new_password": "NewPassword123!"},
        )
        self.assertEqual(r_adm_reset.status_code, 403)

    def test_08_enforces_checkout_workflow_and_completes_valid_order(self):
        csrf = self._login_customer()
        self.client.post("/api/cart/add", headers={"X-CSRF-Token": csrf}, json={"product_id": 6, "quantity": 1})
        ship = self.client.post(
            "/api/checkout/shipping",
            headers={"X-CSRF-Token": csrf},
            json={
                "full_name": "Yusef",
                "street": "100 EV Way",
                "city": "Austin",
                "country": "USA",
                "postal_code": "78701",
                "phone": "555-0100",
            },
        )
        self.assertEqual(ship.status_code, 200)
        order_id = ship.json()["order_id"]

        # Skipping payment must fail
        skip = self.client.post("/api/checkout/confirm", headers={"X-CSRF-Token": csrf}, json={"order_id": order_id})
        self.assertEqual(skip.status_code, 400)

        # Completing payment allows confirmation
        pay = self.client.post(
            "/api/checkout/payment",
            headers={"X-CSRF-Token": csrf},
            json={"order_id": order_id, "method": "mock_card", "card_last4": "4242"},
        )
        self.assertEqual(pay.status_code, 200)

        conf = self.client.post("/api/checkout/confirm", headers={"X-CSRF-Token": csrf}, json={"order_id": order_id})
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(conf.json()["status"], "confirmed")

    def test_09_blocks_2fa_state_machine_bypass_and_allows_valid_2fa(self):
        r = self.client.post(
            "/login",
            data={"username": "dealer_mfa", "password": "Dealer@2026!"},
            follow_redirects=False,
        )
        self.assertEqual(r.status_code, 303)
        self.assertIn("/login/verify-2fa", r.headers["location"])

        # Attempting to skip 2FA must NOT authenticate
        prof = self.client.get("/profile", follow_redirects=False)
        self.assertEqual(prof.status_code, 303)
        self.assertEqual(prof.headers["location"], "/login")

        api_orders = self.client.get("/api/orders")
        self.assertEqual(api_orders.status_code, 401)

        # Completing 2FA grants access
        r2 = self.client.post("/login/verify-2fa", data={"code": "482910"}, follow_redirects=False)
        self.assertEqual(r2.status_code, 303)
        prof_ok = self.client.get("/profile")
        self.assertEqual(prof_ok.status_code, 200)
        self.assertIn("dealer_mfa", prof_ok.text)

    def test_10_csrf_protection_enforced(self):
        self._login_customer()
        r = self.client.post("/api/cart/add", json={"product_id": 1, "quantity": 1})
        self.assertEqual(r.status_code, 403)

    def test_11_admin_product_create_requires_three_valid_images(self):
        self.client.post("/login", data={"username": "admin", "password": "Admin@2026!"}, follow_redirects=False)
        self.client.post("/login/verify-2fa", data={"code": "774411"}, follow_redirects=False)
        csrf = self._get_csrf()
        sample_img = Path(ROOT / "static" / "images" / "tesla-model-s.jpg").read_bytes()

        # Fewer than 3 images rejected
        r_two = self.client.post(
            "/admin/products/create",
            data={"name": "Two Img EV", "brand": "Test", "category_id": 1, "price": 50000, "stock": 5, "csrf_token": csrf},
            files=[
                ("images", ("a.jpg", sample_img, "image/jpeg")),
                ("images", ("b.jpg", sample_img, "image/jpeg")),
            ],
            follow_redirects=False,
        )
        self.assertEqual(r_two.status_code, 400)

        # Disguised non-image file rejected
        r_fake = self.client.post(
            "/admin/products/create",
            data={"name": "Fake Img EV", "brand": "Test", "category_id": 1, "price": 50000, "stock": 5, "csrf_token": csrf},
            files=[
                ("images", ("a.jpg", sample_img, "image/jpeg")),
                ("images", ("b.jpg", sample_img, "image/jpeg")),
                ("images", ("evil.jpg", b"not-a-real-image-payload", "image/jpeg")),
            ],
            follow_redirects=False,
        )
        self.assertEqual(r_fake.status_code, 400)

        # 3 valid images succeed
        r_ok = self.client.post(
            "/admin/products/create",
            data={"name": "Lucid Air Touring Test", "brand": "Lucid", "category_id": 1, "price": 79900, "stock": 4, "csrf_token": csrf},
            files=[
                ("images", ("a.jpg", sample_img, "image/jpeg")),
                ("images", ("b.jpg", sample_img, "image/jpeg")),
                ("images", ("c.jpg", sample_img, "image/jpeg")),
            ],
            follow_redirects=False,
        )
        self.assertEqual(r_ok.status_code, 303)
        details = self.client.get("/cars/lucid-air-touring-test")
        self.assertEqual(details.status_code, 200)
        self.assertIn("/static/uploads/products/", details.text)

        # Clean up uploaded test artifacts
        up_dir = ROOT / "static" / "uploads" / "products"
        if up_dir.exists():
            for f in up_dir.iterdir():
                f.unlink()


if __name__ == "__main__":
    unittest.main()
