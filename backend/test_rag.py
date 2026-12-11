import rag
from types import SimpleNamespace

class FakeCollection:
    def query(self, query_embeddings, n_results, where=None):
        return {
            "documents": [["멀리 있는 청크"]],
            "metadatas": [[{"source": "a.txt", "chunk": 0}]],
            "distances": [[2.0]],
        }

class FakeCollection_2:
    def query(self, query_embeddings, n_results, where=None):
        return {
            "documents": [["멀리 있는 청크"]],
            "metadatas": [[{"source": "a.txt", "chunk": 0}]],
            "distances": [[0.5]],
        }

def make_response(content=None, tool_calls=None):
    msg = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

def test_answer_with_tools_searches_then_answers(monkeypatch):
    call = SimpleNamespace(
        id="c1",
        function=SimpleNamespace(
            name="search_docs",
            arguments='{"query": "크레딧"}'
        ),
    )

    responses = iter([
        make_response(tool_calls=[call]),
        make_response(content="최종 답변"),
    ])

    calls = []

    monkeypatch.setattr(
        rag.llm.chat.completions,
        "create",
        lambda **kw: next(responses)
    )
    monkeypatch.setattr(
        rag,
        "search_docs",
        lambda q, c, u: calls.append(q) or "문서 내용"
    )

    result = rag.answer_with_tools("질문", [], None, "testuser")

    assert result == "최종 답변"
    assert calls == ["크레딧"]

def test_answer_with_tools_gives_up_after_3_rounds(monkeypatch):
    call = SimpleNamespace(
        id="c1",
        function=SimpleNamespace(
            name="search_docs",
            arguments='{"query": "크레딧"}'
        ),
    )

    calls = []

    monkeypatch.setattr(
        rag.llm.chat.completions,
        "create",
        lambda **kw: make_response(tool_calls=[call])
    )
    monkeypatch.setattr(
        rag,
        "search_docs",
        lambda q, c, u: calls.append(q) or "문서 내용"
    )

    result = rag.answer_with_tools("질문", [], None, "testuser")

    assert result == "문서에서 찾을 수 없습니다."
    assert calls == ["크레딧", "크레딧", "크레딧"]

def test_answer_with_rag_returns_not_found_when_all_chunks_far(monkeypatch):
    monkeypatch.setattr(rag, "embed", lambda texts: [[0.0]])

    result = rag.answer_with_rag(
        "질문", FakeCollection(), [], "testuser"
    )

    assert result["answer"] == "문서에서 찾을 수 없습니다"
    assert result["sources"] == []

def test_answer_with_rag_sends_flat_message_dicts(monkeypatch):
    sent = {}

    def fake_create(model, messages):
        sent["messages"] = messages
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="답")
                )
            ]
        )

    monkeypatch.setattr(rag, "embed", lambda texts: [[0.0]])
    monkeypatch.setattr(
        rag.llm.chat.completions,
        "create",
        fake_create
    )

    history = [
        {"role": "user", "content": "이전 질문"},
        {"role": "assistant", "content": "이전 답"}
    ]

    result = rag.answer_with_rag(
        "질문", FakeCollection_2(), history, "testuser"
    )

    assert all(isinstance(m, dict) for m in sent["messages"])
    assert sent["messages"][-1]["role"] == "user"
    assert len(sent["messages"]) == 3
    assert result["answer"] == "답"

def test_answer_with_rag_filters_by_username(monkeypatch):
    seen = {}

    class SpyCollection:
        def query(self, query_embeddings, n_results, where = None):
            seen["where"] = where
            return {"documents": [[]], "metadatas": [[]], "distances": [[]]}

    monkeypatch.setattr(rag, "embed", lambda texts: [[0.0]])
    rag.answer_with_rag("질문", SpyCollection(), [], "alice")

    assert seen["where"] == {"username": "alice"}

def test_index_document_scopes_by_username(monkeypatch):
    seen = {}

    class SpyCollection:
        def delete(self, where):
            seen["delete"] = where
        def upsert(self, ids, documents, embeddings, metadatas):
            seen["ids"] = ids
            seen["metadatas"] = metadatas

    monkeypatch.setattr(rag, "embed", lambda texts: [[0.0] for _ in texts])
    rag.index_document("a.txt", "안녕하세요 " * 50, SpyCollection(), "alice")

    assert seen["delete"] == {
        "$and": [
            {"source": "a.txt"},
            {"username": "alice"}
        ]
    }
    assert seen["metadatas"][0]["username"] == "alice"
    assert seen["ids"][0].startswith("alice - a.txt - ")