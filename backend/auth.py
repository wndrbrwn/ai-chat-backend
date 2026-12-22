import os
import uuid
from datetime import datetime, timedelta, timezone
import bcrypt
import jwt

SECRET_KEY = os.environ["JWT_SECRET"]
ALGORITHM = "HS256"
EXPIRE_MINUTES = 30
GUEST_PREFIX = "guest:"


def hash_password(password: str) -> str:
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")

def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))

def new_guest_name() -> str:
    return f"{GUEST_PREFIX}{uuid.uuid4().hex}"

def is_guest(username: str) -> bool:
    return username.startswith(GUEST_PREFIX)

def create_access_token(username: str) -> str:
    payload = {
        "sub": username,
        "exp": datetime.now(timezone.utc) + timedelta(minutes = EXPIRE_MINUTES),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm = ALGORITHM)

def decode_access_token(token: str):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms = [ALGORITHM])
        return payload["sub"]
    except jwt.InvalidTokenError:
        return None