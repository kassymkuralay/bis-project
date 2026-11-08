from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
from pwdlib import PasswordHash

from app.config import ACCESS_TOKEN_MINUTES, SECRET_KEY


password_hash = PasswordHash.recommended()
JWT_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, saved_hash: str) -> bool:
    try:
        return password_hash.verify(password, saved_hash)
    except (ValueError, TypeError):
        return False


def create_access_token(user_id: int) -> tuple[str, str, datetime]:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=ACCESS_TOKEN_MINUTES)
    token_id = str(uuid4())
    token = jwt.encode(
        {"sub": str(user_id), "jti": token_id, "iat": now, "exp": expires_at},
        SECRET_KEY,
        algorithm=JWT_ALGORITHM,
    )
    return token, token_id, expires_at

