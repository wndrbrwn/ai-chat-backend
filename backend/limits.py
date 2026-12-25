"""외부 AI API 호출 횟수를 사용자별, IP별, 전체로 나눠 하루 단위로 제한한다."""
import hashlib
import hmac
import os
import sqlite3
from datetime import datetime, timezone

import database
from auth import SECRET_KEY

DEFAULT_LIMITS = {
    "DAILY_LIMIT_PER_USER": 10,
    "DAILY_LIMIT_PER_IP": 20,
    "DAILY_LIMIT_TOTAL": 45,
}
PERSONAL_MESSAGE = "오늘 체험할 수 있는 질문 한도를 모두 사용했어요. 내일 다시 이용해 주세요."
TOTAL_MESSAGE = "오늘 데모 전체 이용 한도에 도달했어요. 내일 다시 이용해 주세요."


class LimitExceeded(Exception):
    pass


def get_limit(name):
    return int(os.getenv(name) or DEFAULT_LIMITS[name])

def client_ip(request):
    """프록시 뒤라면 CLIENT_IP_HEADER가 가리키는 헤더에서, 아니면 연결 주소에서 IP를 읽는다.

    X-Forwarded-For의 첫 값은 접속자가 꾸며 보낼 수 있으므로 자동으로 믿지 않는다.
    """
    header = os.getenv("CLIENT_IP_HEADER")
    if header and request.headers.get(header):
        return request.headers[header].strip()
    return request.client.host if request.client else "unknown"

def hash_ip(ip):
    # IP 원문은 저장하지 않는다
    return hmac.new(SECRET_KEY.encode("utf-8"), ip.encode("utf-8"), hashlib.sha256).hexdigest()[:32]

def get_scopes(username, ip):
    return [
        ("total", get_limit("DAILY_LIMIT_TOTAL"), TOTAL_MESSAGE),
        (f"user:{username}", get_limit("DAILY_LIMIT_PER_USER"), PERSONAL_MESSAGE),
        (f"ip:{hash_ip(ip)}", get_limit("DAILY_LIMIT_PER_IP"), PERSONAL_MESSAGE),
    ]

def today_utc():
    return datetime.now(timezone.utc).date().isoformat()

def remaining_calls(username, ip):
    """사용자, IP, 전체 한도 중 가장 적게 남은 횟수."""
    conn = sqlite3.connect(database.DB_PATH)
    try:
        used = dict(conn.execute("SELECT scope, calls FROM api_usage WHERE day = ?", (today_utc(),)))
    finally:
        conn.close()
    return max(0, min(limit - used.get(scope, 0) for scope, limit, _ in get_scopes(username, ip)))

def reserve_calls(username, ip, calls):
    """호출 calls회를 미리 차감한다. 한도를 넘으면 아무것도 차감하지 않고 LimitExceeded."""
    today = today_utc()
    scopes = get_scopes(username, ip)

    conn = sqlite3.connect(database.DB_PATH, isolation_level = None)
    try:
        # 확인과 차감 사이에 다른 요청이 끼어들지 못하게 쓰기 잠금을 먼저 잡는다
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("DELETE FROM api_usage WHERE day < ?", (today,))
            for scope, limit, message in scopes:
                row = conn.execute(
                    "SELECT calls FROM api_usage WHERE day = ? AND scope = ?", (today, scope)
                ).fetchone()
                if (row[0] if row else 0) + calls > limit:
                    raise LimitExceeded(message)
            for scope, _, _ in scopes:
                conn.execute("""
                    INSERT INTO api_usage (day, scope, calls) VALUES (?, ?, ?)
                    ON CONFLICT (day, scope) DO UPDATE SET calls = calls + excluded.calls
                    """, (today, scope, calls))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
