import os
import tempfile

# 테스트가 실제 키나 개발용 데이터(chat_history.db, chroma_db)를 건드리지 않게 한다
os.environ["OPENROUTER_API_KEY"] = "test-key"
os.environ["JWT_SECRET"] = (
    "test-only-jwt-secret-key-at-least-32-bytes"
)
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["CHROMA_MODE"] = "memory"
os.environ["ALLOWED_ORIGINS"] = "http://localhost:5173"
