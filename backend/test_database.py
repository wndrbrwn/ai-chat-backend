import sqlite3
import pytest
import database

@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_database()

def test_sessions_are_separated(temp_db):
    database.save_exchange("alice", "a", "질문a", "답변a")
    database.save_exchange("alice", "b", "질문b", "답변b")
    assert database.get_messages("alice", "a") == [
        {"role": "user", "content": "질문a"},
        {"role": "assistant", "content": "답변a"},
    ]

def test_users_are_separated(temp_db):
    database.save_exchange("alice", "s1", "질문", "답변")
    assert database.get_messages("bob", "s1") == []
    assert database.get_sessions("bob") == []

def test_delete_messages(temp_db):
    database.save_exchange("alice", "s1", "질문", "답변")
    database.delete_messages("alice", "s1")
    assert database.get_messages("alice", "s1") == []

def test_get_sessions(temp_db):
    database.save_exchange("alice", "b", "x", "y")
    database.save_exchange("alice", "a", "x", "y")
    assert database.get_sessions("alice") == ["a", "b"]

def test_save_exchange_rolls_back(temp_db):
    with pytest.raises(sqlite3.IntegrityError):
        database.save_exchange("alice", "s1", "질문", None)
    assert database.get_messages("alice", "s1") == []

def test_update_message(temp_db):
    database.save_exchange("alice", "s1", "old", "답변")
    database.update_message(1, "new")
    assert database.get_messages("alice", "s1") == [
        {"role": "user", "content": "new"},
        {"role": "assistant", "content": "답변"},
    ]

def test_sources_are_kept_out_of_llm_history(temp_db):
    sources = [{"source": "a.txt", "chunk": 0, "text": "근거"}]
    database.save_exchange("alice", "s1", "질문", "답변", sources)

    assert database.get_messages("alice", "s1")[1] == {"role": "assistant", "content": "답변"}
    assert database.get_messages_with_sources("alice", "s1") == [
        {"role": "user", "content": "질문"},
        {"role": "assistant", "content": "답변", "sources": sources},
    ]

def test_old_database_gains_sources_column_without_losing_data(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "old.db"))
    conn = sqlite3.connect(database.DB_PATH)
    conn.execute("""CREATE TABLE chat_messages (
        message_id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL,
        username TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL)""")
    conn.execute("INSERT INTO chat_messages VALUES (1, 's1', 'alice', 'user', '옛 질문')")
    conn.commit()
    conn.close()

    database.init_database()
    database.init_database()

    assert database.get_messages_with_sources("alice", "s1") == [{"role": "user", "content": "옛 질문"}]
