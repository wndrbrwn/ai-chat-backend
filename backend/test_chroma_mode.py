import pytest
import rag


def add_one(client):
    client.get_or_create_collection("mode_test").upsert(
        ids = ["1"], documents = ["문서"], embeddings = [[0.1, 0.2]]
    )

def test_persistent_mode_writes_to_chroma_path(monkeypatch, tmp_path):
    monkeypatch.setenv("CHROMA_MODE", "persistent")
    monkeypatch.setenv("CHROMA_PATH", str(tmp_path / "index"))

    add_one(rag.create_chroma_client())

    assert (tmp_path / "index" / "chroma.sqlite3").exists()

def test_persistent_is_default(monkeypatch, tmp_path):
    monkeypatch.delenv("CHROMA_MODE")
    monkeypatch.delenv("CHROMA_PATH", raising = False)
    monkeypatch.chdir(tmp_path)

    add_one(rag.create_chroma_client())

    assert (tmp_path / "chroma_db" / "chroma.sqlite3").exists()

def test_memory_mode_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv("CHROMA_MODE", "memory")
    monkeypatch.chdir(tmp_path)

    add_one(rag.create_chroma_client())

    assert list(tmp_path.iterdir()) == []

def test_unknown_mode_is_rejected(monkeypatch):
    monkeypatch.setenv("CHROMA_MODE", "typo")

    with pytest.raises(ValueError):
        rag.create_chroma_client()
