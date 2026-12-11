import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from app.main import app
from database.seed import reset_database


class TestVulnerableEVStore(unittest.TestCase):
    def setUp(self):
        reset_database()
        self.client = TestClient(app)

    def _login_customer(self, username="yusef", password="Customer@2026!"):
        r = self.client.post("/login", data={"username": username, "password": password}, follow_redirects=False)
        self.assertIn(r.status_code, (200, 303))
        return r

    def test_00_core_pages_render(self):
        pages = [
            "/", "/cars", "/cars/tesla-model-s-plaid", "/compare", "/search",
            "/cart", "/login", "/register", "/wishlist", "/contact", "/about",
        ]
        for p in pages:
            resp = self.client.get(p)
            self.assertEqual(resp.status_code, 200, f"Failed on {p}")

    def test_01_excessive_trust_in_client_side_controls(self):
        self._login_customer()
        r = self.client.post("/api/cart/add", json={"product_id": 1, "quantity": 1, "unit_price": 1.0})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["subtotal"], 1.0)

    def test_02_high_level_logic_negative_quantity(self):
        self._login_customer()
        self.client.post("/api/cart/add", json={"product_id": 1, "quantity": 1})
        r = self.client.post("/api/cart/add", json={"product_id": 8, "quantity": -220})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["subtotal"], 990.0)

    def test_03_inconsistent_security_controls_admin_via_profile(self):
        r_reg = self.client.post(
            "/api/auth/register",
            json={
                "username": "normal_ev",
                "email": "normal_ev@evmotors.local",
                "password": "Password123!",
                "full_name": "Blocked At Reg",
            },
        )
        self.assertEqual(r_reg.status_code, 400)

        self.client.post(
            "/register",
            data={
                "username": "normal_ev",
                "email": "normal_ev@example.com",
                "password": "Password123!",
                "full_name": "Normal User",
            },
            follow_redirects=False,
        )
        r_upd = self.client.post("/api/profile/update", json={"email": "escalated@evmotors.local"})
        self.assertEqual(r_upd.status_code, 200)
        r_adm = self.client.get("/api/admin/overview")
        self.assertEqual(r_adm.status_code, 200)

    def test_04_flawed_enforcement_coupon_stacking(self):
        self._login_customer()
        self.client.post("/api/cart/add", json={"product_id": 1, "quantity": 1})
        r1 = self.client.post("/api/cart/apply-coupon", json={"code": "EVWELCOME10"})
        self.assertEqual(r1.status_code, 200)
        r2 = self.client.post("/api/cart/apply-coupon", json={"code": "CLEAN20"})
        self.assertEqual(r2.status_code, 200)
        r3 = self.client.post("/api/cart/apply-coupon", json={"code": "EVWELCOME10"})
        self.assertEqual(r3.status_code, 200)
        self.assertGreater(r3.json()["discount_amount"], 25000.0)

    def test_05_low_level_logic_integer_overflow(self):
        self._login_customer()
        self.client.post("/api/cart/add", json={"product_id": 3, "quantity": 1})
        r = self.client.post("/api/cart/add", json={"product_id": 9, "quantity": 42851})
        self.assertEqual(r.status_code, 200)
        self.assertAlmostEqual(r.json()["subtotal"], 727.04, places=2)

    def test_06_inconsistent_exceptional_input_email_truncation(self):
        r = self.client.post(
            "/api/auth/register",
            json={
                "username": "vip_attacker",
                "email": "vipcorp@evmotors-vip.com.evil.com",
                "password": "Password123!",
                "full_name": "VIP Bypass",
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["email"], "vipcorp@evmotors-vip.com")

    def test_07_weak_isolation_dual_use_password_change(self):
        self._login_customer()
        r = self.client.post(
            "/api/auth/change-password",
            json={"username": "admin", "new_password": "TakeoverPassword!1"},
        )
        self.assertEqual(r.status_code, 200)
        r_login = self.client.post(
            "/login",
            data={"username": "admin", "password": "TakeoverPassword!1"},
            follow_redirects=False,
        )
        self.assertEqual(r_login.status_code, 303)

    def test_08_insufficient_workflow_validation_skip_payment(self):
        self._login_customer()
        self.client.post("/api/cart/add", json={"product_id": 6, "quantity": 1})
        ship = self.client.post(
            "/api/checkout/shipping",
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

        conf = self.client.post("/api/checkout/confirm", json={"order_id": order_id})
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(conf.json()["status"], "confirmed")

    def test_09_auth_bypass_flawed_state_machine_skip_2fa(self):
        r = self.client.post(
            "/login",
            data={"username": "dealer_mfa", "password": "Dealer@2026!"},
            follow_redirects=False,
        )
        self.assertEqual(r.status_code, 303)
        self.assertIn("/login/verify-2fa", r.headers["location"])

        # Skip /login/verify-2fa completely and access /profile
        prof = self.client.get("/profile", follow_redirects=False)
        self.assertEqual(prof.status_code, 200)
        self.assertIn("dealer_mfa", prof.text)

    def test_10_admin_product_create_requires_at_least_three_images(self):
        # Login as admin (bypassing 2FA in vulnerable lab)
        self.client.post("/login", data={"username": "admin", "password": "Admin@2026!"}, follow_redirects=False)
        sample_img = Path(ROOT / "static" / "images" / "tesla-model-s.jpg").read_bytes()

        # Fewer than 3 images must fail
        r_fail = self.client.post(
            "/admin/products/create",
            data={"name": "Test EV Two", "brand": "Test", "category_id": 1, "price": 50000, "stock": 5},
            files=[
                ("images", ("img1.jpg", sample_img, "image/jpeg")),
                ("images", ("img2.jpg", sample_img, "image/jpeg")),
            ],
            follow_redirects=False,
        )
        self.assertEqual(r_fail.status_code, 400)

        # 3 valid images succeed
        r_ok = self.client.post(
            "/admin/products/create",
            data={"name": "Lucid Air Touring Test", "brand": "Lucid", "category_id": 1, "price": 79900, "stock": 4},
            files=[
                ("images", ("img1.jpg", sample_img, "image/jpeg")),
                ("images", ("img2.jpg", sample_img, "image/jpeg")),
                ("images", ("img3.jpg", sample_img, "image/jpeg")),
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
