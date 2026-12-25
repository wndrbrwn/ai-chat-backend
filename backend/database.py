import json
import os
import sqlite3

DB_PATH = os.getenv("DB_PATH", "chat_history.db")

def init_database():
    conn = sqlite3.connect(DB_PATH)
    try:
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS chat_messages (
                message_id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                username TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                sources TEXT
            )
        """)

        # sources 열이 생기기 전에 만든 DB에는 열만 추가한다
        columns = [row[1] for row in cursor.execute("PRAGMA table_info(chat_messages)")]
        if "sources" not in columns:
            cursor.execute("ALTER TABLE chat_messages ADD COLUMN sources TEXT")

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS api_usage (
                day TEXT NOT NULL,
                scope TEXT NOT NULL,
                calls INTEGER NOT NULL,
                PRIMARY KEY (day, scope)
            )
        """)

        conn.commit()

    finally:
        conn.close()

def create_user(username, password_hash):
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, password_hash)
        )
        conn.commit()
    finally:
        conn.close()

def get_user(username):
    conn = sqlite3.connect(DB_PATH)
    try:
        cursor = conn.execute(
            "SELECT username, password_hash FROM users WHERE username = ?",
            (username,)
        )
        row = cursor.fetchone()

        if row is None:
            return None
        
        return {
            "username": row[0],
            "password_hash": row[1]
        }
    finally:
        conn.close()

def save_exchange(username, session_id, question, answer, sources = None):
    conn = sqlite3.connect(DB_PATH)

    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO chat_messages(username, session_id, role, content)
            VALUES(?, ?, ?, ?)
            """,
            (username, session_id, "user", question)
            )
        cursor.execute("""
            INSERT INTO chat_messages(username, session_id, role, content, sources)
            VALUES(?, ?, ?, ?, ?)
            """,
            (username, session_id, "assistant", answer,
             json.dumps(sources, ensure_ascii = False) if sources else None)
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

def get_messages(username, session_id):
    conn = sqlite3.connect(DB_PATH)

    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT role, content
            FROM chat_messages
            WHERE session_id = ? AND username = ?
            ORDER BY message_id
            """, (session_id, username,))

        rows = cursor.fetchall()
        
        messages = []

        for role, content in rows:
            messages.append({
                "role": role,
                "content": content
            })

        return messages    
    
    finally:
        conn.close()
    

def get_messages_with_sources(username, session_id):
    """화면 표시용. LLM에 보내는 기록은 근거가 섞이지 않도록 get_messages를 쓴다."""
    conn = sqlite3.connect(DB_PATH)

    try:
        rows = conn.execute("""
            SELECT role, content, sources
            FROM chat_messages
            WHERE session_id = ? AND username = ?
            ORDER BY message_id
            """, (session_id, username)).fetchall()
    finally:
        conn.close()

    messages = []
    for role, content, sources in rows:
        message = {"role": role, "content": content}
        if sources:
            message["sources"] = json.loads(sources)
        messages.append(message)
    return messages

def delete_messages(username, session_id):
    conn = sqlite3.connect(DB_PATH)

    try:
        cursor = conn.cursor()

        cursor.execute(
            """
            DELETE FROM chat_messages 
            WHERE session_id = ? AND username = ?
            """,
            (session_id, username)
            )

        conn.commit()

    finally:    
        conn.close()

def transfer_messages(old_username, new_username):
    """게스트의 대화를 새로 가입한 계정으로 옮긴다."""
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(
            "UPDATE chat_messages SET username = ? WHERE username = ?",
            (new_username, old_username)
        )
        conn.commit()
    finally:
        conn.close()

def update_message(message_id, new_content):
    conn = sqlite3.connect(DB_PATH)
    
    try:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE chat_messages
            SET content = ?
            WHERE message_id = ?
            """,
            (new_content, message_id)
        )

        conn.commit()

    finally:
        conn.close()

def get_sessions(username):
    conn = sqlite3.connect(DB_PATH)

    try:    
        cursor = conn.cursor()

        cursor.execute("""
            SELECT DISTINCT session_id
            FROM chat_messages
            WHERE username = ?
            ORDER BY session_id
        """, (username,))

        rows = cursor.fetchall()

        sessions = []

        for row in rows:
            sessions.append(row[0])
        return sessions

    finally:

        conn.close()