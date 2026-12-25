"""기본 문서(openrouter_*.txt)를 미리 계산한 벡터로 색인한다. 임베딩 API는 호출하지 않는다."""
import base64
import hashlib
import json
from array import array
from pathlib import Path

from chunk_demo import chunk_text
from rag import CHUNK_OVERLAP, CHUNK_SIZE

BASE_DIR = Path(__file__).parent
SEED_PATH = BASE_DIR / "seed" / "base_docs.json"
# 기본 문서의 소유자 이름. 회원가입으로는 만들 수 없다
BASE_USER = "__base__"
# 화면에 파일명 대신 보여줄 이름
BASE_TITLES = {
    "openrouter_api_quickstart.txt": "API 시작 가이드",
    "openrouter_faq_billing.txt": "요금제 안내",
    "openrouter_faq_general.txt": "자주 묻는 질문",
    "openrouter_terms.txt": "이용약관 (영문)",
}


class SeedError(Exception):
    pass


def read_document(source):
    return (BASE_DIR / source).read_text(encoding = "utf-8")

def text_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def encode_vectors(vectors):
    return base64.b64encode(array("f", [x for v in vectors for x in v]).tobytes()).decode("ascii")

def decode_vectors(data, dimension):
    flat = array("f", base64.b64decode(data))
    return [flat[i : i + dimension].tolist() for i in range(0, len(flat), dimension)]

def load_seed(path = SEED_PATH):
    """벡터 파일을 읽어 문서별 (source, chunks, vectors)를 돌려준다. 원문과 맞지 않으면 SeedError."""
    seed = json.loads(Path(path).read_text(encoding = "utf-8"))
    if (seed["chunk_size"], seed["chunk_overlap"]) != (CHUNK_SIZE, CHUNK_OVERLAP):
        raise SeedError("벡터 파일의 청크 설정이 현재 설정과 다릅니다. export_seed.py를 다시 실행하세요.")

    documents = []
    for doc in seed["documents"]:
        text = read_document(doc["source"])
        chunks = chunk_text(text, CHUNK_SIZE, CHUNK_OVERLAP)
        vectors = decode_vectors(doc["vectors"], seed["dimension"])
        if text_hash(text) != doc["sha256"] or len(chunks) != len(vectors):
            raise SeedError(f"{doc['source']}이(가) 벡터 파일과 다릅니다. export_seed.py를 다시 실행하세요.")
        documents.append((doc["source"], chunks, vectors))
    return documents

def ensure_base_documents(collection, path = SEED_PATH):
    """기본 문서가 색인에 없으면 채운다. 새로 추가한 청크 수를 돌려준다."""
    documents = load_seed(path)
    expected = sum(len(chunks) for _, chunks, _ in documents)
    if len(collection.get(where = {"username": BASE_USER}, include = [])["ids"]) == expected:
        return 0

    for source, chunks, vectors in documents:
        collection.upsert(
            ids = [f"{BASE_USER} - {source} - {i}" for i in range(len(chunks))],
            documents = chunks,
            embeddings = vectors,
            metadatas = [{"source": source, "chunk": i, "username": BASE_USER} for i in range(len(chunks))],
        )
    return expected
