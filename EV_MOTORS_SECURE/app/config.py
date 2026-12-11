import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_PATH = BASE_DIR / "database" / "ev_motors_secure.db"
DATABASE_URL = f"sqlite:///{DATABASE_PATH}"

APP_NAME = "EV MOTORS (Hardened Edition)"
ENVIRONMENT = "secure"
HOST = "127.0.0.1"
PORT = 8002

# Runtime-generated or environment-provided strong secret key
SECRET_KEY = os.environ.get("EV_MOTORS_SECRET_KEY") or secrets.token_hex(32)
SESSION_COOKIE_NAME = "ev_sec_session"
PREAUTH_COOKIE_NAME = "ev_sec_preauth"
SESSION_TTL_HOURS = 12
PREAUTH_TTL_MINUTES = 10

SHIPPING_FLAT_FEE = 450.0
TAX_RATE = 0.05
MAX_CART_QTY_PER_ITEM = 20

RESTRICTED_EMAIL_DOMAINS = ("@evmotors.local", "@evmotors-vip.com")
