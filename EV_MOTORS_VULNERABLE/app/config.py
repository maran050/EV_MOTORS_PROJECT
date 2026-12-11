import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_PATH = BASE_DIR / "database" / "ev_motors_vulnerable.db"
DATABASE_URL = f"sqlite:///{DATABASE_PATH}"

APP_NAME = "EV MOTORS (Training Lab)"
ENVIRONMENT = "vulnerable"
HOST = "127.0.0.1"
PORT = 8001

# VULNERABILITY #4: Weak predictable secret key in training version
SECRET_KEY = "ev-motors-dev-insecure-secret-key"
SESSION_COOKIE_NAME = "ev_vuln_session"

SHIPPING_FLAT_FEE = 450.0
TAX_RATE = 0.05
VIP_DISCOUNT_RATE = 0.35

# VULNERABILITY #6: Truncation limit applied AFTER validation
EMAIL_TRUNCATE_LEN = 24
