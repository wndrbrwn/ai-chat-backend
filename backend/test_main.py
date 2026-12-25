import os
os.environ.setdefault("OPENROUTER_API_KEY", "test-key")
from types import SimpleNamespace
import database
import main
import pytest
from fastapi.testclient import TestClient
from database import save_exchange, get_messages

client = TestClient(main.app)

@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_database()

@pytest.fixture
def auth_override():
    main.app.dependency_overrides[main.get_current_user] = (
        lambda: {"username": "testuser"}
    )

    yield
    main.app.dependency_overrides.clear()

def get_token(username):
    client.post("/signup", json = {"username": username, "password": "password123"})
    res = client.post("/login", data = {"username": username, "password": "password123"})
    return res.json()["access_token"]

def test_ask_returns_fake_answer(tmp_path, monkeypatch, auth_override):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_database()
    async def fake_ai(question, message):
        return "fake answer"
    monkeypatch.setattr(main, "get_ai_response", fake_ai)

    response = client.post("/ask", json = {"session_id": "a", "question": "hi"})

    assert response.status_code == 200
    assert response.json() == {"answer": "fake answer"}
    assert database.get_messages("testuser", "a") == [
        {"role": "user", "content": "hi"}, 
        {"role": "assistant", "content": "fake answer"}
        ]

def test_ask_returns_502_when_ai_fails(tmp_path, monkeypatch, auth_override):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_database()

    async def fail(question, messages):
        raise Exception("AI DOWN")

    monkeypatch.setattr(main, "get_ai_response", fail)

    response = client.post("/ask", json={"session_id": "a", "question": "hi"})

    assert response.status_code == 502
    assert database.get_messages("testuser", "a") == []

def make_fake_create(texts, fail = False):
    async def fake_create(**kwargs):
        if fail:
            raise Exception("fake failure")
        
        async def gen():
            for t in texts:
                yield SimpleNamespace(
                    choices = [SimpleNamespace(delta=SimpleNamespace(content = t))]
                )
        return gen()
    return fake_create

def test_stream_returns_joined_text_and_saves(tmp_path, monkeypatch, auth_override):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_database()
    monkeypatch.setattr(
        main.client.chat.completions, "create", make_fake_create(["안", "녕"])
    )

    response = client.post("/ask-stream", json = {"session_id": "b", "question": "hi"})

    assert response.text == "안녕"
    assert database.get_messages("testuser", "b") == [
         {"role": "user", "content": "hi"}, 
        {"role": "assistant", "content": response.text}
        ]

def test_stream_failure_sends_message_and_does_not_save(tmp_path, monkeypatch, auth_override):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_database()
    monkeypatch.setattr(
        main.client.chat.completions, "create", make_fake_create([], fail = True)
    )

    response = client.post("/ask-stream", json={"session_id": "c", "question": "hi"})
    
    assert "AI 서비스 요청에 실패했습니다." in response.text
    assert database.get_messages("testuser", "c") == []

def test_stream_returns_502_when_fails_before_first_chunk(tmp_path, monkeypatch, auth_override):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_database()

    async def fake_create(*args, **kwargs):
        raise Exception("fail")
    
    monkeypatch.setattr(main.client.chat.completions, "create", fake_create)

    response = client.post("/ask-stream", json = {"session_id": "c", "question": "hi"})

    assert response.status_code == 502
    assert database.get_messages("testuser", "c") == []

def test_ask_doc_returns_fake_answer(monkeypatch, auth_override):
    def fake_answer_with_rag(question, collection, history, username):
        return {"answer": "fake answer",
                "sources": []}

    monkeypatch.setattr(main, "answer_with_rag", fake_answer_with_rag)

    response = client.post("/ask-doc", json = {"session_id": "a", "question": "테스트 질문"})

    assert response.status_code == 200
    assert response.json() == {"answer": "fake answer",
                               "sources": []}

def test_ask_doc_returns_502_when_rag_fails(monkeypatch, auth_override):
    def fake_answer_with_rag(question, collection, history, username):
        raise Exception("RAG 실패")

    monkeypatch.setattr(main, "answer_with_rag", fake_answer_with_rag)

    response = client.post("/ask-doc", json = {"session_id": "a", "question": "테스트 질문"})

    assert response.status_code == 502
    assert response.json()["detail"] == "문서 질의에 실패했습니다."

def test_ask_doc_save_exchange_success(monkeypatch, temp_db, auth_override):
    monkeypatch.setattr(main, "answer_with_rag", lambda question, collection, history, username: 
        {
        "answer": "hello",
        "sources": "a"
        }
    )

    response = client.post("/ask-doc", json = {"session_id": "a", "question": "테스트 질문"})
    
    saved = get_messages("testuser", "a")

    assert response.status_code == 200
    assert response.json() == {"answer": "hello", "sources": "a"}
    assert [m["role"] for m in saved] == ["user", "assistant"]

def test_upload_document_success(monkeypatch, auth_override):
    monkeypatch.setattr("main.index_document", lambda source, text, collection, username: 3)

    response = client.post(
        "/documents", 
        files = {"file": ("a.txt", "안녕하세요".encode("utf-8"), "text/plain")},
    )

    assert response.status_code == 200
    assert response.json() == {"source": "a.txt", "chunks": 3}

def test_upload_document_rejects_non_txt(auth_override):
    response = client.post(
        "/documents",
        files = {"file": ("b.pdf", b"dummy", "application/pdf")},
    )

    assert response.status_code == 400

def test_upload_document_payload_too_large(auth_override):
    response = client.post(
        "/documents",
        files = {"file": ("b.txt", b"a" * (1 * 1024 * 1024 + 1), "text/plain")},
    )

    assert response.status_code == 413

def test_ask_agent_success_and_saves(monkeypatch, temp_db, auth_override):
    monkeypatch.setattr(main, "answer_with_tools", lambda q, h, c, u: "fake answer")

    response = client.post("/ask-agent", json = {"session_id": "d", "question": "hi"})

    assert response.status_code == 200
    assert response.json() == {"answer": "fake answer"}
    assert len(database.get_messages("testuser", "d")) == 2


def test_ask_agent_failure_returns_502(monkeypatch, temp_db, auth_override):
    def fake(q, h, c, u):
        raise Exception("fail")
    monkeypatch.setattr(main, "answer_with_tools", fake)

    response = client.post("/ask-agent", json = {"session_id": "e", "question": "hi"})

    assert response.status_code == 502
    assert database.get_messages("testuser", "e") == []

def test_allowed_origins_from_env(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.vercel.app/, http://localhost:5173")

    assert main.get_allowed_origins() == ["https://a.vercel.app", "http://localhost:5173"]

def test_allowed_origins_default(monkeypatch):
    monkeypatch.delenv("ALLOWED_ORIGINS", raising = False)

    assert main.get_allowed_origins() == ["http://localhost:5173"]

def test_cors_rejects_unknown_origin():
    allowed = client.get("/", headers = {"Origin": "http://localhost:5173"})
    unknown = client.get("/", headers = {"Origin": "https://evil.example"})

    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in unknown.headers

def test_health_needs_no_login():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

def test_signup_success(temp_db):
    response = client.post("/signup", json = {"username": "userA", "password": "password123"})

    assert response.status_code == 201
    assert response.json() == {"username": "userA", "transferred": False}

def test_signup_duplicate_username(temp_db):
    payload = {"username": "userA", "password": "password123"}

    client.post("/signup", json = payload)

    response = client.post("signup", json = payload)

    assert response.status_code == 409
    assert response.json()["detail"] == "이미 존재하는 사용자입니다."

def test_login_wrong_password(temp_db):
    client.post("/signup", json={"username": "userA", "password": "password123"})

    response = client.post("/login", data = {"username": "userA", "password": "wrongpassword"})

    assert response.status_code == 401
    assert response.json()["detail"] == "아이디 또는 비밀번호가 올바르지 않습니다."

def test_ask_without_token_returns_401(temp_db):
    response = client.post("/ask", json={"session_id": "test", "question": "안녕하세요"})

    assert response.status_code == 401

def test_ask_invalid_token_returns_401(temp_db):
    response = client.post("/ask",
        json={
            "session_id": "test",
            "question": "안녕하세요"
        },
        headers={
            "Authorization": "Bearer invalid-token"
        }
    )

    assert response.status_code == 401

def test_ask_with_real_token(monkeypatch, temp_db):
    # 1. 회원가입
    signup_response = client.post(
        "/signup",
        json={
            "username": "userA",
            "password": "password123"
        }
    )

    assert signup_response.status_code == 201

    # 2. 로그인
    login_response = client.post(
        "/login",
        data={
            "username": "userA",
            "password": "password123"
        }
    )

    assert login_response.status_code == 200

    token = login_response.json()["access_token"]

    # 3. 기존 /ask 테스트와 같은 방식으로 AI 호출을 monkeypatch
    async def fake_ai(question, message):
        return "fake answer"

    monkeypatch.setattr(main, "get_ai_response", fake_ai)
    
    # 4. 실제 JWT를 넣어 /ask 호출

    response = client.post(
        "/ask",
        json={
            "session_id": "test",
            "question": "안녕하세요"
        },
        headers={
            "Authorization": f"Bearer {token}"
        }
    )

    assert response.status_code == 200

def test_other_user_cannot_delete_session():
    token_b = get_token("user_b")
    save_exchange("user_a", "s1", "질문", "답변")

    res = client.delete("/sessions/s1", headers = {"Authorization": f"Bearer {token_b}"})

    assert res.status_code == 404
    assert len(get_messages("user_a", "s1")) == 2

def test_list_messages_returns_only_own(temp_db, auth_override):
    save_exchange("testuser", "s1", "질문", "답변")
    save_exchange("other", "s1", "남의 질문", "남의 답변")

    res = client.get("/sessions/s1/messages")

    assert res.status_code == 200
    assert res.json() == {
    "messages": [
            {"role": "user", "content": "질문"},
            {"role": "assistant", "content": "답변"}
        ]
    }

def test_upload_document_without_token_returns_401():
    response = client.post("/documents", files = {"file": ("a.txt", b"hi", "text/plain")})
    assert response.status_code == 401

def test_signup_rejects_password_over_bcrypt_limit():
    response = client.post("/signup", json = {"username": "userA", "password": "가" * 25})

    assert response.status_code == 400
    assert "비밀번호가 너무 깁니다" in response.json()["detail"]
    assert database.get_user("userA") is None

def test_longest_allowed_password_can_log_in():
    password = "가" * 24
    client.post("/signup", json = {"username": "userA", "password": password})

    assert client.post("/login", data = {"username": "userA", "password": password}).status_code == 200

def test_login_with_too_long_password_returns_401():
    client.post("/signup", json = {"username": "userA", "password": "a" * 72})

    assert client.post("/login", data = {"username": "userA", "password": "a" * 73}).status_code == 401
