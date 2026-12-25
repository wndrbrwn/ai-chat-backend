import chromadb
import pytest
from fastapi.testclient import TestClient
import auth
import database
import main
import rag
from seed import BASE_USER
from test_rag import make_response

client = TestClient(main.app)


@pytest.fixture(autouse = True)
def temp_db(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_database()

@pytest.fixture
def docs(monkeypatch):
    """기본 문서 하나와 회원 문서 하나가 들어 있는 색인."""
    chroma = chromadb.EphemeralClient()
    col = chroma.get_or_create_collection("guest_test")
    for owner, source in [(BASE_USER, "base.txt"), ("alice", "private.txt")]:
        col.upsert(ids = [owner], documents = [source], embeddings = [[0.0, 0.0]],
                   metadatas = [{"source": source, "chunk": 0, "username": owner}])
    monkeypatch.setattr(main, "collection", col)
    monkeypatch.setattr(rag, "embed", lambda texts: [[0.0, 0.0] for _ in texts])
    monkeypatch.setattr(rag.llm.chat.completions, "create", lambda **kw: make_response("답"))
    yield col
    chroma.delete_collection("guest_test")

def bearer(token):
    return {"Authorization": f"Bearer {token}"}

def guest_headers():
    return bearer(client.post("/guest").json()["access_token"])

def ask_sources(headers):
    res = client.post("/ask-doc", json = {"session_id": "s", "question": "질문"}, headers = headers)
    assert res.status_code == 200
    return [s["source"] for s in res.json()["sources"]]

def upload(headers, name, text = "내용"):
    return client.post("/documents", files = {"file": (name, text.encode(), "text/plain")}, headers = headers)

def doc_names(headers):
    return [(d["source"], d["base"]) for d in client.get("/documents", headers = headers).json()["documents"]]

def test_guest_sees_base_documents_only(docs):
    assert auth.is_guest(client.post("/guest").json()["username"])
    assert doc_names(guest_headers()) == [("base.txt", True)]

def test_guest_searches_only_base_documents(docs):
    assert ask_sources(guest_headers()) == ["base.txt"]

def test_member_searches_only_own_documents(docs):
    client.post("/signup", json = {"username": "alice", "password": "password123"})

    assert ask_sources(bearer(auth.create_access_token("alice"))) == ["private.txt"]

def test_guest_can_chat(monkeypatch):
    async def answer(question, messages):
        return "답"
    monkeypatch.setattr(main, "get_ai_response", answer)

    res = client.post("/ask", json = {"session_id": "s", "question": "질문"}, headers = guest_headers())

    assert res.json() == {"answer": "답"}

def test_guest_can_stream(monkeypatch):
    async def stream(*args):
        yield "답"
    monkeypatch.setattr(main, "stream_ai_response", stream)

    res = client.post("/ask-stream", json = {"session_id": "s", "question": "질문"}, headers = guest_headers())

    assert res.text == "답"

def test_guest_cannot_use_agent():
    res = client.post("/ask-agent", json = {"session_id": "s", "question": "질문"}, headers = guest_headers())

    assert res.status_code == 403
    assert "게스트" in res.json()["detail"]

def test_guest_searches_own_upload_with_base_documents(docs):
    first, second = guest_headers(), guest_headers()

    assert upload(first, "mine.txt").status_code == 200

    assert sorted(ask_sources(first)) == ["base.txt", "mine.txt"]
    assert ask_sources(second) == ["base.txt"]

def test_guest_keeps_only_latest_upload(docs):
    headers = guest_headers()
    upload(headers, "old.txt")
    upload(headers, "new.txt")

    assert doc_names(headers) == [("new.txt", False), ("base.txt", True)]

def test_failed_upload_keeps_previous_document(docs, monkeypatch):
    headers = guest_headers()
    upload(headers, "old.txt")
    def fail(texts):
        raise RuntimeError
    monkeypatch.setattr(rag, "embed", fail)

    assert upload(headers, "new.txt").status_code == 502
    assert doc_names(headers) == [("old.txt", False), ("base.txt", True)]

def test_guest_upload_size_limit(docs):
    headers = guest_headers()

    assert upload(headers, "a.txt", "a" * main.MAX_GUEST_UPLOAD_BYTES).status_code == 200
    assert upload(headers, "b.txt", "a" * (main.MAX_GUEST_UPLOAD_BYTES + 1)).status_code == 413

@pytest.mark.parametrize("length", [1, 480, 481, 600, 601, 2000])
def test_document_text_is_restored(docs, length):
    headers = guest_headers()
    text = "".join(chr(0xAC00 + i) for i in range(length))
    upload(headers, "a.txt", text)

    res = client.get("/documents/text", params = {"source": "a.txt"}, headers = headers)

    assert res.json() == {"text": text}

def test_document_text_is_private_except_base(docs):
    headers = guest_headers()
    def read(**params):
        return client.get("/documents/text", params = params, headers = headers).status_code

    assert read(source = "base.txt", base = True) == 200
    assert read(source = "private.txt") == 404
    assert read(source = "private.txt", base = True) == 404

def test_signup_takes_over_guest_history_and_documents(docs):
    headers = guest_headers()
    upload(headers, "mine.txt")
    ask_sources(headers)
    token = headers["Authorization"].removeprefix("Bearer ")

    res = client.post("/signup", json = {"username": "bob", "password": "password123", "guest_token": token})

    member = bearer(auth.create_access_token("bob"))
    assert res.json() == {"username": "bob", "transferred": True}
    assert client.get("/sessions", headers = member).json() == {"sessions": ["s"]}
    assert doc_names(member) == [("mine.txt", False)]
    assert ask_sources(member) == ["mine.txt"]
    assert client.get("/sessions", headers = headers).json() == {"sessions": []}
    assert doc_names(headers) == [("base.txt", True)]

def test_signup_cannot_take_over_member(docs):
    client.post("/signup", json = {"username": "alice", "password": "password123"})
    token = auth.create_access_token("alice")

    res = client.post("/signup", json = {"username": "bob", "password": "password123", "guest_token": token})

    assert res.status_code == 201
    assert res.json()["transferred"] is False
    assert doc_names(bearer(token)) == [("private.txt", False)]

def test_taken_username_does_not_move_guest_data(docs):
    client.post("/signup", json = {"username": "alice", "password": "password123"})
    headers = guest_headers()
    ask_sources(headers)
    token = headers["Authorization"].removeprefix("Bearer ")

    res = client.post("/signup", json = {"username": "alice", "password": "password123", "guest_token": token})

    assert res.status_code == 409
    assert client.get("/sessions", headers = headers).json() == {"sessions": ["s"]}

def test_guests_do_not_share_sessions(docs):
    first, second = guest_headers(), guest_headers()
    ask_sources(first)

    assert client.get("/sessions", headers = first).json() == {"sessions": ["s"]}
    assert client.get("/sessions", headers = second).json() == {"sessions": []}

@pytest.mark.parametrize("username", [BASE_USER, "guest:someone"])
def test_reserved_names_cannot_sign_up(username):
    res = client.post("/signup", json = {"username": username, "password": "password123"})

    assert res.status_code == 409

def test_forged_guest_token_is_rejected():
    import jwt
    forged = jwt.encode({"sub": "guest:x"}, "another-secret-key-that-is-32-bytes-long", algorithm = "HS256")

    assert client.get("/sessions", headers = bearer(forged)).status_code == 401

def test_sources_include_text_and_survive_reopening(docs):
    headers = guest_headers()
    expected = [{"source": "base.txt", "chunk": 0, "text": "base.txt"}]

    res = client.post("/ask-doc", json = {"session_id": "s", "question": "질문"}, headers = headers)
    reopened = client.get("/sessions/s/messages", headers = headers).json()["messages"]

    assert res.json()["sources"] == expected
    assert reopened[1]["sources"] == expected
