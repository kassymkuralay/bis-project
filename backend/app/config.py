import os
import secrets
from sqlalchemy.engine import make_url

from dotenv import load_dotenv

load_dotenv()

APP_ENV = os.getenv("APP_ENV", "development").strip().casefold()
if APP_ENV not in {"development", "test", "production"}:
    raise RuntimeError("APP_ENV must be development, test, or production.")

configured_secret = os.getenv("JWT_SECRET_KEY")
if configured_secret and (
    len(configured_secret) < 32 or configured_secret.startswith("replace-with-")
):
    raise RuntimeError("Set JWT_SECRET_KEY to a private random value of at least 32 characters.")

# A fresh key keeps first-time local runs usable. Set JWT_SECRET_KEY in .env
# so login sessions remain valid after the backend restarts.
SECRET_KEY = configured_secret or secrets.token_urlsafe(48)
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./gym_booking.db")
if APP_ENV == "test" and not DATABASE_URL.strip().casefold().startswith("sqlite"):
    raise RuntimeError("APP_ENV=test requires an isolated SQLite DATABASE_URL.")
configured_cors_origins = os.getenv("CORS_ORIGINS")
CORS_ORIGINS = [
    origin.strip()
    for origin in (configured_cors_origins or "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]
ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "60"))
if not 5 <= ACCESS_TOKEN_MINUTES <= 1440:
    raise RuntimeError("ACCESS_TOKEN_MINUTES must be between 5 and 1440.")
configured_frontend_base_url = os.getenv("FRONTEND_BASE_URL")
FRONTEND_BASE_URL = (configured_frontend_base_url or "http://127.0.0.1:5173").rstrip("/")
DATABASE_SSLMODE = os.getenv("DATABASE_SSLMODE", "").strip().casefold()
if DATABASE_SSLMODE and DATABASE_SSLMODE not in {
    "disable", "allow", "prefer", "require", "verify-ca", "verify-full"
}:
    raise RuntimeError("DATABASE_SSLMODE is not a supported PostgreSQL SSL mode.")

def _positive_int_setting(name: str, default: int, *, allow_zero: bool = False) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer.") from exc
    minimum = 0 if allow_zero else 1
    if value < minimum:
        raise RuntimeError(f"{name} must be at least {minimum}.")
    return value


DATABASE_POOL_SIZE = _positive_int_setting("DATABASE_POOL_SIZE", 5)
DATABASE_MAX_OVERFLOW = _positive_int_setting("DATABASE_MAX_OVERFLOW", 5, allow_zero=True)
DATABASE_POOL_TIMEOUT = _positive_int_setting("DATABASE_POOL_TIMEOUT", 3)
DATABASE_POOL_RECYCLE = _positive_int_setting("DATABASE_POOL_RECYCLE", 1800)
DATABASE_CONNECT_TIMEOUT = _positive_int_setting("DATABASE_CONNECT_TIMEOUT", 3)

if APP_ENV == "production":
    if not configured_secret:
        raise RuntimeError("JWT_SECRET_KEY must be set in production.")
    try:
        database_url = make_url(DATABASE_URL)
    except Exception as exc:
        raise RuntimeError("DATABASE_URL is invalid in production.") from exc
    if database_url.get_backend_name() != "postgresql":
        raise RuntimeError("Production must use the configured PostgreSQL database.")
    if not CORS_ORIGINS or not configured_frontend_base_url:
        raise RuntimeError("Production requires explicit CORS_ORIGINS and FRONTEND_BASE_URL settings.")
    configured_sslmode = DATABASE_SSLMODE or database_url.query.get("sslmode", "")
    if configured_sslmode not in {"require", "verify-ca", "verify-full"}:
        raise RuntimeError("Production PostgreSQL connections must use SSL mode require or stronger.")

SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "").strip()
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").strip().casefold() == "true"
TERMS_POLICY_VERSION = os.getenv("TERMS_POLICY_VERSION", "v1")
PRIVACY_POLICY_VERSION = os.getenv("PRIVACY_POLICY_VERSION", "v1")

