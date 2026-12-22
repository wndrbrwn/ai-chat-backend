"""로컬 색인에 이미 있는 openrouter_*.txt 벡터를 seed/base_docs.json으로 내보낸다.

임베딩 API를 호출하지 않는다. 문서를 바꿨다면 먼저 앱에서 그 문서를 업로드한 뒤 실행한다.
사용법: python export_seed.py <문서를 업로드한 사용자 이름>
"""
import json
import sys

from dotenv import load_dotenv
load_dotenv()

from chunk_demo import chunk_text
from embed_demo import EMBEDDING_MODEL
from rag import CHUNK_OVERLAP, CHUNK_SIZE, collection
from seed import BASE_DIR, SEED_PATH, encode_vectors, read_document, text_hash


def export_document(source, username):
    text = read_document(source)
    chunks = chunk_text(text, CHUNK_SIZE, CHUNK_OVERLAP)
    stored = collection.get(
        where = {"$and": [{"source": source}, {"username": username}]},
        include = ["documents", "metadatas", "embeddings"],
    )
    rows = sorted(
        zip(stored["metadatas"], stored["documents"], stored["embeddings"]),
        key = lambda row: row[0]["chunk"],
    )
    if [document for _, document, _ in rows] != chunks:
        sys.exit(f"{source}: 색인된 내용이 현재 문서와 다릅니다. 다시 업로드한 뒤 실행하세요.")
    vectors = [vector.tolist() for _, _, vector in rows]
    return {"source": source, "sha256": text_hash(text), "vectors": encode_vectors(vectors)}, len(vectors[0])

def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sources = sorted(path.name for path in BASE_DIR.glob("openrouter_*.txt"))
    exported = [export_document(source, sys.argv[1]) for source in sources]
    SEED_PATH.parent.mkdir(exist_ok = True)
    SEED_PATH.write_text(json.dumps({
        "model": EMBEDDING_MODEL,
        "chunk_size": CHUNK_SIZE,
        "chunk_overlap": CHUNK_OVERLAP,
        "dimension": exported[0][1],
        "documents": [document for document, _ in exported],
    }, indent = 1) + "\n", encoding = "utf-8")
    print(f"{len(exported)}개 문서를 {SEED_PATH}에 저장했습니다.")

if __name__ == "__main__":
    main()
