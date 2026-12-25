import os
import json
from collections import Counter
import chromadb
from openai import OpenAI
from embed_demo import embed
from chunk_demo import chunk_text

MAX_DISTANCE = 1.5
MAX_TOOL_ROUNDS = 3
CHUNK_SIZE = 600
CHUNK_OVERLAP = 120

def create_chroma_client():
    """CHROMA_MODE: persistent(기본, 디스크에 저장) 또는 memory(재시작하면 초기화)."""
    mode = os.getenv("CHROMA_MODE", "persistent")
    if mode == "persistent":
        return chromadb.PersistentClient(path = os.getenv("CHROMA_PATH", "chroma_db"))
    if mode == "memory":
        return chromadb.EphemeralClient()
    raise ValueError(f"CHROMA_MODE는 persistent 또는 memory여야 합니다: {mode}")

chroma_client = create_chroma_client()
collection = chroma_client.get_or_create_collection(name = "docs")
llm = OpenAI(
    base_url = "https://openrouter.ai/api/v1",
    api_key = os.environ["OPENROUTER_API_KEY"],
)
TOOL_MODEL = os.getenv("TOOL_MODEL", "openrouter/free")

SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "search_docs",
        "description": "사용자가 업로드한 문서의 내용을 묻는 질문일 때 관련 문서 조각을 검색한다. 인사나 일반 대화에는 사용하지 않는다.",
        "parameters": { "type": "object", "properties": {
            "query": {"type": "string", 
                      "description": "문서에서 검색할 내용이나 사용자의 질문입니다."
                },
            },
            "required": ["query"],
        },
    },
}

def search_docs(query, collection, username):
    results = collection.query(query_embeddings = embed([query]), n_results = 5, where = {"username": username},)
    return "\n\n".join(results["documents"][0])

def index_document(source, text, collection, username):
    collection.delete(where = {"$and": [{"source": source}, {"username": username}]})
    chunks = chunk_text(text, CHUNK_SIZE, CHUNK_OVERLAP)
    ids = [f"{username} - {source} - {i}" for i in range(len(chunks))]
    metadatas = [{"source": source, "chunk": i, "username": username} for i in range(len(chunks))]
    collection.upsert(ids = ids, documents = chunks, embeddings = embed(chunks), metadatas = metadatas)
    return len(chunks)

def list_documents(collection, username):
    """사용자가 가진 문서의 (이름, 청크 수) 목록."""
    metadatas = collection.get(where = {"username": username}, include = ["metadatas"])["metadatas"]
    return sorted(Counter(m["source"] for m in metadatas).items())

def read_document_text(source, collection, username):
    """청크의 겹친 부분을 빼고 이어 붙여 원문을 되살린다. 문서가 없으면 None."""
    found = collection.get(where = {"$and": [{"source": source}, {"username": username}]},
                           include = ["documents", "metadatas"])
    pairs = sorted(zip(found["metadatas"], found["documents"]), key = lambda p: p[0]["chunk"])
    if not pairs:
        return None
    return "".join(text[:CHUNK_SIZE - CHUNK_OVERLAP] for _, text in pairs)

def delete_other_documents(source, collection, username):
    collection.delete(where = {"$and": [{"source": {"$ne": source}}, {"username": username}]})

def transfer_documents(collection, old_username, new_username):
    """저장된 벡터를 그대로 써서 문서 소유자를 바꾼다. 임베딩 API는 호출하지 않는다."""
    found = collection.get(where = {"username": old_username}, include = ["documents", "embeddings", "metadatas"])
    if not found["ids"]:
        return
    collection.upsert(
        ids = [f"{new_username} - {m['source']} - {m['chunk']}" for m in found["metadatas"]],
        documents = found["documents"],
        embeddings = found["embeddings"],
        metadatas = [{**m, "username": new_username} for m in found["metadatas"]],
    )
    collection.delete(ids = found["ids"])

def answer_with_rag(question, collection, history, username):
    """username에 목록을 주면 그 소유자들의 문서를 함께 검색한다."""
    owner = username if isinstance(username, str) else {"$in": username}
    search_query = rewrite_query(question, history)
    results = collection.query(query_embeddings = embed([search_query]), n_results = 5, where = {"username": owner},)
    chunks = results["documents"][0]
    metadatas = results["metadatas"][0] 
    distances = results["distances"][0]
    history = history or []

    pairs = [(c, m) for c, m, d in zip(chunks, metadatas, distances) if d < MAX_DISTANCE]
    if not pairs:
        return {"answer": "문서에서 찾을 수 없습니다", "sources": []}
    chunks = [c for c, m in pairs]

    context = "\n\n".join(chunks)

    prompt = f"""아래 문서만 근거로 한국어로 답하세요.
    문서에 없는 내용이면 "문서에서 찾을 수 없습니다"라고 답하세요.

    [문서]
    {context}

    [질문]
    {search_query}"""

    response = llm.chat.completions.create(
        model = "openrouter/free",
        messages = history[-6:] + [{"role": "user", "content": prompt}]
    )

    return {
        "answer": response.choices[0].message.content,
        "sources": [
            {"source": m["source"], "chunk": m["chunk"], "text": c} for c, m in pairs
        ]
        }

def answer_with_tools(question, history, collection, username):
    messages = [
        {
            "role": "system",
            "content": "반드시 제공된 문서 내용에 근거하여 답변하고, 문서에서 근거를 찾을 수 없으면 추측하지 말고 모른다고 답하세요."
        }
    ] + history[-6:] + [
        {
            "role": "user",
            "content": question
        }
    ]

    for _ in range(MAX_TOOL_ROUNDS):
        response = llm.chat.completions.create(
            model="openrouter/free",
            messages=messages,
            tools=[SEARCH_TOOL],
        )
        msg = response.choices[0].message

        if not msg.tool_calls:
            return msg.content

        messages.append(msg)

        for call in msg.tool_calls:
            args = json.loads(call.function.arguments)
            result = search_docs(args["query"], collection, username)

            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": result
            })

    return "문서에서 찾을 수 없습니다."

   

def rewrite_query(question, history):
    if not history:
        return question
    
    conversation = "\n".join(
        f"{m['role']}: {m['content']}" for m in history[-6:]
    )

    prompt = f"""아래 대화 기록을 참고해 후속 질문을 문서 검색에 쓸 수 있는
    독립적인 한 문장 질문으로 다시 쓰세요. 질문만 출력하고 다른 말은 쓰지 마세요.

    [대화 기록]
    {conversation}

    [후속 질문]
    {question}"""

    try:
        response = llm.chat.completions.create(
            model = "openrouter/free",
            messages = [{"role": "user", "content": prompt}],
        )
        
        return response.choices[0].message.content.strip()
        
    except Exception:
        return question