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
                role TEXT NOT NULL,
                content TEXT NOT NULL
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL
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

def save_message(session_id, role, content):
    conn = sqlite3.connect(DB_PATH)
    try:
        cursor = conn.cursor()
        
        cursor.execute("""
            INSERT INTO chat_messages(session_id, role, content)
            VALUES(?, ?, ?)
            """,
            (session_id, role, content)
            )
        
        conn.commit()
    
    finally:
        conn.close()

def save_exchange(session_id, question, answer):
    conn = sqlite3.connect(DB_PATH)

    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO chat_messages(session_id, role, content)
            VALUES(?, ?, ?)
            """,
            (session_id, "user", question)
            )
        cursor.execute("""
            INSERT INTO chat_messages(session_id, role, content)
            VALUES(?, ?, ?)
            """,
            (session_id, "assistant", answer)
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

def get_messages(session_id):
    conn = sqlite3.connect(DB_PATH)

    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT message_id, session_id, role, content
            FROM chat_messages
            WHERE session_id = ?
            ORDER BY message_id
            """, (session_id,))

        rows = cursor.fetchall()
        
        messages = []

        for message_id, session_id, role, content in rows:
            messages.append({
                "role": role,
                "content": content
            })

        return messages    
    
    finally:
        conn.close()
    

def delete_messages(session_id):
    conn = sqlite3.connect(DB_PATH)

    try:
        cursor = conn.cursor()

        cursor.execute(
            "DELETE FROM chat_messages WHERE session_id = ?",
            (session_id,)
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

def get_sessions():
    conn = sqlite3.connect(DB_PATH)

    try:    
        cursor = conn.cursor()

        cursor.execute("""
            SELECT DISTINCT session_id
            FROM chat_messages
            ORDER BY session_id
        """)

        rows = cursor.fetchall()

        sessions = []

        for row in rows:
            sessions.append(row[0])
        return sessions

    finally:

        conn.close()