from concurrent.futures import ThreadPoolExecutor
import sqlite3
import pytest
from fastapi.testclient import TestClient
import database
import limits
import main

client = TestClient(main.app)


@pytest.fixture(autouse = True)
def setup(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_database()
    set_limits(monkeypatch)
    monkeypatch.delenv("CLIENT_IP_HEADER", raising = False)
    monkeypatch.setattr(main, "answer_with_rag", lambda *a: {"answer": "답", "sources": []})

def set_limits(monkeypatch, user = 100, ip = 100, total = 100):
    monkeypatch.setenv("DAILY_LIMIT_PER_USER", str(user))
    monkeypatch.setenv("DAILY_LIMIT_PER_IP", str(ip))
    monkeypatch.setenv("DAILY_LIMIT_TOTAL", str(total))

def usage():
    conn = sqlite3.connect(database.DB_PATH)
    try:
        return dict(conn.execute("SELECT scope, calls FROM api_usage").fetchall())
    finally:
        conn.close()

def guest():
    return {"Authorization": f"Bearer {client.post('/guest').json()['access_token']}"}

def ask(headers, session = "s"):
    return client.post("/ask-doc", json = {"session_id": session, "question": "질문"}, headers = headers)

def test_user_limit(monkeypatch):
    set_limits(monkeypatch, user = 1)
    limits.reserve_calls("a", "1.1.1.1", 1)

    with pytest.raises(limits.LimitExceeded, match = "질문 한도"):
        limits.reserve_calls("a", "2.2.2.2", 1)
    limits.reserve_calls("b", "1.1.1.1", 1)

def test_ip_limit_covers_many_users(monkeypatch):
    set_limits(monkeypatch, ip = 2)
    limits.reserve_calls("a", "1.1.1.1", 1)
    limits.reserve_calls("b", "1.1.1.1", 1)

    with pytest.raises(limits.LimitExceeded):
        limits.reserve_calls("c", "1.1.1.1", 1)
    limits.reserve_calls("c", "2.2.2.2", 1)

def test_total_limit(monkeypatch):
    set_limits(monkeypatch, total = 2)
    limits.reserve_calls("a", "1.1.1.1", 1)
    limits.reserve_calls("b", "2.2.2.2", 1)

    with pytest.raises(limits.LimitExceeded, match = "전체"):
        limits.reserve_calls("c", "3.3.3.3", 1)

def test_rejected_call_is_not_counted(monkeypatch):
    set_limits(monkeypatch, user = 2)
    limits.reserve_calls("a", "1.1.1.1", 1)
    before = usage()

    with pytest.raises(limits.LimitExceeded):
        limits.reserve_calls("a", "1.1.1.1", 2)
    assert usage() == before

def test_usage_from_earlier_days_does_not_count(monkeypatch):
    set_limits(monkeypatch, total = 1)
    conn = sqlite3.connect(database.DB_PATH)
    conn.execute("INSERT INTO api_usage VALUES ('2000-01-01', 'total', 99)")
    conn.commit()
    conn.close()

    limits.reserve_calls("a", "1.1.1.1", 1)

def test_concurrent_requests_cannot_exceed_limit(monkeypatch):
    set_limits(monkeypatch, total = 5)

    def attempt(i):
        try:
            limits.reserve_calls(f"user{i}", f"10.0.0.{i}", 1)
            return True
        except limits.LimitExceeded:
            return False

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(attempt, range(20))) == 5

def test_ip_is_not_stored_in_plain_text():
    limits.reserve_calls("a", "203.0.113.7", 1)

    assert not any("203.0.113.7" in scope for scope in usage())

def test_ask_doc_returns_429_before_calling_ai(monkeypatch):
    set_limits(monkeypatch, total = 1)
    headers = guest()
    assert ask(headers).status_code == 200
    monkeypatch.setattr(main, "answer_with_rag", lambda *a: pytest.fail("AI를 호출하면 안 됩니다"))

    res = ask(headers)

    assert res.status_code == 429
    assert res.json()["detail"] == limits.TOTAL_MESSAGE

def test_follow_up_question_costs_two_calls():
    headers = guest()
    ask(headers)
    ask(headers)

    assert usage()["total"] == 3

@pytest.mark.parametrize("path", ["/ask", "/ask-stream", "/ask-agent", "/documents"])
def test_every_ai_endpoint_is_limited(monkeypatch, path):
    set_limits(monkeypatch, total = 0)
    monkeypatch.setitem(main.app.dependency_overrides, main.get_current_user, lambda: {"username": "member"})
    body = ({"files": {"file": ("a.txt", b"hi", "text/plain")}} if path == "/documents"
            else {"json": {"session_id": "s", "question": "질문"}})

    assert client.post(path, **body).status_code == 429

def test_usage_reports_smallest_remaining(monkeypatch):
    set_limits(monkeypatch, user = 10, ip = 20, total = 4)
    headers = guest()
    ask(headers)
    assert client.get("/usage", headers = headers).json() == {"remaining": 3}

    set_limits(monkeypatch, user = 2, ip = 20, total = 45)
    assert client.get("/usage", headers = headers).json() == {"remaining": 1}
    ask(headers, "other")
    assert client.get("/usage", headers = headers).json() == {"remaining": 0}

def test_forwarded_for_is_ignored_by_default(monkeypatch):
    set_limits(monkeypatch, ip = 1)
    ask(guest() | {"X-Forwarded-For": "1.1.1.1"})

    assert ask(guest() | {"X-Forwarded-For": "2.2.2.2"}).status_code == 429

def test_configured_ip_header_is_used(monkeypatch):
    set_limits(monkeypatch, ip = 1)
    monkeypatch.setenv("CLIENT_IP_HEADER", "CF-Connecting-IP")
    assert ask(guest() | {"CF-Connecting-IP": "1.1.1.1"}).status_code == 200

    assert ask(guest() | {"CF-Connecting-IP": "2.2.2.2"}).status_code == 200
    assert ask(guest() | {"CF-Connecting-IP": "1.1.1.1"}).status_code == 429

def test_too_long_question_is_rejected():
    res = client.post("/ask-doc", json = {"session_id": "s", "question": "a" * 1001}, headers = guest())

    assert res.status_code == 422
