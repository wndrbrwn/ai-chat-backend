import os
import uuid
from datetime import datetime, timedelta, timezone
import bcrypt
import jwt

SECRET_KEY = os.environ["JWT_SECRET"]
ALGORITHM = "HS256"
EXPIRE_MINUTES = 30
# 게스트는 다시 로그인할 방법이 없으므로 하루 동안 유지한다
GUEST_EXPIRE_MINUTES = 24 * 60
# bcrypt는 72바이트까지만 처리하고, 더 길면 오류를 낸다
MAX_PASSWORD_BYTES = 72
GUEST_PREFIX = "guest:"


def is_password_too_long(password: str) -> bool:
    return len(password.encode("utf-8")) > MAX_PASSWORD_BYTES

def hash_password(password: str) -> str:
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")

def verify_password(password: str, hashed: str) -> bool:
    if is_password_too_long(password):
        return False
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))

def new_guest_name() -> str:
    return f"{GUEST_PREFIX}{uuid.uuid4().hex}"

def is_guest(username: str) -> bool:
    return username.startswith(GUEST_PREFIX)

def create_access_token(username: str) -> str:
    minutes = GUEST_EXPIRE_MINUTES if is_guest(username) else EXPIRE_MINUTES
    payload = {
        "sub": username,
        "exp": datetime.now(timezone.utc) + timedelta(minutes = minutes),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm = ALGORITHM)

def decode_access_token(token: str):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms = [ALGORITHM])
        return payload["sub"]
    except jwt.InvalidTokenError:
        return None