import os
import secrets

from dotenv import load_dotenv

load_dotenv()

configured_secret = os.getenv("JWT_SECRET_KEY")
if configured_secret and (
    len(configured_secret) < 32 or configured_secret.startswith("replace-with-")
):
    raise RuntimeError("Set JWT_SECRET_KEY to a private random value of at least 32 characters.")

# A fresh key keeps first-time local runs usable. Set JWT_SECRET_KEY in .env
# so login sessions remain valid after the backend restarts.
SECRET_KEY = configured_secret or secrets.token_urlsafe(48)
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./gym_booking.db")
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]
ACCESS_TOKEN_MINUTES = 60

