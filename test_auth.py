import os

os.environ.setdefault("JWT_SECRET", "test-secret-key-for-tests-only")

import auth

def test_password_hash_and_verify():
    password = "mypassword123"

    hashed = auth.hash_password(password)

    assert hashed != password
    assert auth.verify_password(password, hashed) is True
    assert auth.verify_password("wrongpassword", hashed) is False

def test_create_and_decode_access_token():
    token = auth.create_access_token("userA")

    assert auth.decode_access_token(token) == "userA"

def test_decode_invalid_token():
    assert auth.decode_access_token("invalid-token") is None