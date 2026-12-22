import json
import chromadb
import pytest
from fastapi.testclient import TestClient
import main
import rag
import seed


@pytest.fixture
def collection():
    client = chromadb.EphemeralClient()
    yield client.get_or_create_collection("seed_test")
    client.delete_collection("seed_test")

@pytest.fixture(autouse = True)
def no_embedding_calls(monkeypatch):
    def fail(texts):
        raise AssertionError("임베딩 API를 호출하면 안 됩니다")
    monkeypatch.setattr(rag, "embed", fail)

def test_seed_covers_every_base_document():
    # 문서를 고치고 export_seed.py를 다시 실행하지 않으면 load_seed가 실패한다
    sources = sorted(source for source, _, _ in seed.load_seed())

    assert sources == sorted(p.name for p in seed.BASE_DIR.glob("openrouter_*.txt"))

def test_fills_empty_index_once(collection):
    added = seed.ensure_base_documents(collection)

    assert added == collection.count() > 0
    assert seed.ensure_base_documents(collection) == 0
    assert all(m["username"] == seed.BASE_USER for m in collection.get()["metadatas"])

def test_fills_when_only_user_documents_exist(collection):
    collection.upsert(ids = ["alice"], documents = ["개인 문서"], embeddings = [[0.0] * 1536],
                      metadatas = [{"source": "a.txt", "chunk": 0, "username": "alice"}])

    assert seed.ensure_base_documents(collection) > 0
    assert collection.get(where = {"username": "alice"})["documents"] == ["개인 문서"]

def test_vector_finds_its_own_chunk(collection):
    seed.ensure_base_documents(collection)
    source, chunks, vectors = seed.load_seed()[0]

    result = collection.query(query_embeddings = [vectors[3]], n_results = 1)

    assert result["documents"][0] == [chunks[3]]
    assert result["metadatas"][0][0]["source"] == source

@pytest.mark.parametrize("change", [{"chunk_size": 500}, {"sha256": "stale"}])
def test_stale_seed_is_rejected(tmp_path, change):
    data = json.loads(seed.SEED_PATH.read_text(encoding = "utf-8"))
    target = data if "chunk_size" in change else data["documents"][0]
    target.update(change)
    path = tmp_path / "seed.json"
    path.write_text(json.dumps(data), encoding = "utf-8")

    with pytest.raises(seed.SeedError):
        seed.load_seed(path)

def test_server_starts_with_base_documents():
    with TestClient(main.app):
        assert main.collection.get(where = {"username": seed.BASE_USER}, limit = 1)["ids"]

def test_server_starts_even_if_seed_is_broken(monkeypatch):
    def broken(collection):
        raise seed.SeedError("broken")
    monkeypatch.setattr(main, "ensure_base_documents", broken)

    with TestClient(main.app) as client:
        assert client.get("/").status_code == 200
