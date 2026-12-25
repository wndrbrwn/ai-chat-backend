import os
import logging
import sqlite3
from contextlib import asynccontextmanager
from dotenv import load_dotenv
load_dotenv()
from database import (
    init_database,
    get_messages,
    get_messages_with_sources,
    get_sessions,
    delete_messages,
    transfer_messages,
    save_exchange,
    create_user,
    get_user
)
from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Depends
from pydantic import BaseModel, Field, field_validator
from openai import AsyncOpenAI
from limits import LimitExceeded, client_ip, remaining_calls, reserve_calls
from rag import (
    MAX_TOOL_ROUNDS,
    answer_with_rag,
    answer_with_tools,
    collection,
    delete_other_documents,
    index_document,
    list_documents,
    read_document_text,
    transfer_documents
)
from seed import BASE_TITLES, BASE_USER, ensure_base_documents
from fastapi.responses import StreamingResponse
from fastapi.security import OAuth2PasswordRequestForm, OAuth2PasswordBearer
from auth import hash_password, verify_password, create_access_token, decode_access_token, is_guest, is_password_too_long, new_guest_name
from fastapi.middleware.cors import CORSMiddleware

MAX_UPLOAD_BYTES = 1 * 1024 * 1024
MAX_GUEST_UPLOAD_BYTES = 100 * 1024
MAX_QUESTION_LENGTH = 1000

oauth2_scheme = OAuth2PasswordBearer(tokenUrl = "login")

async def get_ai_response(question, messages):
    request_messages = messages[-6:] + [
    {"role": "user", "content": question}
    ]

    response = await client.chat.completions.create(
        model = "openrouter/free",
        messages = request_messages
    )
    answer = response.choices[0].message.content
    return answer

async def stream_ai_response(username, session_id, question, messages):
    request_messages = messages[-6:] + [
        {"role": "user", "content": question}
    ]
    
    chunks = []
    
    try:
        stream = await client.chat.completions.create(
            model = "openrouter/free",
            messages = request_messages,
            stream = True
        )

        
        async for chunk in stream:
            if not chunk.choices:
                continue
            text = chunk.choices[0].delta.content
            if text:
                chunks.append(text)
                yield text
    
    except Exception:
        logger.exception("OpenRouter 요청 실패")
        raise

    answer = "".join(chunks)
    save_exchange(username, session_id, question, answer)

def get_current_user(token: str = Depends(oauth2_scheme)):
    username = decode_access_token(token)
    
    if username is None:
        raise HTTPException(status_code = 401, detail = "유효하지 않은 토큰입니다.", headers = {"WWW-Authenticate": "Bearer"},)
    
    # 게스트는 DB에 저장하지 않는다. 서명된 토큰만으로 확인하므로 서버가 재시작해도 유효하다
    if is_guest(username):
        return {"username": username}

    user = get_user(username)
    
    if user is None:
        raise HTTPException(status_code = 401, detail = "유효하지 않은 토큰입니다.", headers = {"WWW-Authenticate": "Bearer"},)
    
    return user

def get_current_member(user: dict = Depends(get_current_user)):
    if is_guest(user["username"]):
        raise HTTPException(status_code = 403, detail = "게스트는 이용할 수 없는 기능입니다. 회원가입 후 이용해 주세요.")
    return user


@asynccontextmanager
async def lifespan(app):
    try:
        logger.info("기본 문서 준비 완료, 새로 색인한 청크 = %s", ensure_base_documents(collection))
    except Exception:
        # 기본 문서가 없어도 나머지 기능은 쓸 수 있으므로 서버는 계속 띄운다
        logger.exception("기본 문서 준비 실패")
    yield

def get_allowed_origins():
    """ALLOWED_ORIGINS: 쉼표로 구분한 프론트 주소 목록."""
    origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173").split(",")
    return [origin.strip().rstrip("/") for origin in origins if origin.strip()]

app = FastAPI(lifespan = lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
)
init_database()
logging.basicConfig(
    level = logging.INFO,
    format = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)
client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"]
)


def charge(request, user, calls):
    """외부 AI API를 부르기 전에 하루 한도에서 차감한다. 실패한 호출도 제공자 한도를 쓰므로 돌려주지 않는다."""
    try:
        reserve_calls(user["username"], client_ip(request), calls)
    except LimitExceeded as e:
        raise HTTPException(status_code = 429, detail = str(e))

class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    question: str = Field(min_length=1, max_length=MAX_QUESTION_LENGTH)

    @field_validator("session_id", "question", mode="before")
    @classmethod
    def validate_input(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value      

class DocRequest(BaseModel):
    question: str = Field(min_length=1)     
        
class UserMessage(BaseModel):
    name: str
    message: str

class SignupRequest(BaseModel):
    username: str = Field(min_length=3)
    password: str = Field(min_length=8)
    # 게스트로 쓰던 대화와 문서를 새 계정으로 옮길 때만 보낸다
    guest_token: str | None = None

def take_over_guest(guest_token, username):
    """게스트의 대화와 문서를 옮긴다. 실패해도 가입은 유지하고 False를 돌려준다."""
    guest = decode_access_token(guest_token)
    if guest is None or not is_guest(guest):
        return False
    try:
        transfer_documents(collection, guest, username)
        transfer_messages(guest, username)
    except Exception:
        logger.exception("게스트 기록 이전 실패")
        return False
    return True

@app.post("/signup", status_code=201)
def signup(data: SignupRequest):
    if data.username == BASE_USER or is_guest(data.username):
        raise HTTPException(status_code = 409, detail = "사용할 수 없는 아이디입니다.")
    if is_password_too_long(data.password):
        raise HTTPException(status_code = 400, detail = "비밀번호가 너무 깁니다. 영문 72자, 한글 24자 이내로 입력해 주세요.")
    try:
        create_user(data.username, hash_password(data.password))
    except sqlite3.IntegrityError:
        raise HTTPException(status_code = 409, detail = "이미 존재하는 사용자입니다.")
    transferred = take_over_guest(data.guest_token, data.username) if data.guest_token else False
    return {"username": data.username, "transferred": transferred}

@app.post("/login")
def login(form: OAuth2PasswordRequestForm = Depends()):
    user = get_user(form.username)
    if user is None or not verify_password(form.password, user["password_hash"]):
        raise HTTPException(status_code = 401, detail = "아이디 또는 비밀번호가 올바르지 않습니다.")
    
    return {
        "access_token": create_access_token(form.username),
        "token_type": "bearer"
    }

@app.post("/guest")
def guest_login():
    username = new_guest_name()
    return {
        "access_token": create_access_token(username),
        "token_type": "bearer",
        "username": username
    }

@app.get("/")
def root():
    return {"message": "My first FastAPI server"}

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/hello")
def hello(name: str):
    return {"message": f"안녕하세요, {name}님!"}

@app.post("/message")
def receive_message(data: UserMessage):
    return {"reply": f"{data.name}님, {data.message} 메시지를 받았습니다."}

@app.post("/ask")
async def ask_ai(request: Request, data: ChatRequest, user: dict = Depends(get_current_user)):
    # 1. 데이터베이스에서 이전 대화 불러오기
    messages = get_messages(user["username"], data.session_id)
    charge(request, user, 1)

    try:
        # 2. AI에게 질문 전달
        answer = await get_ai_response(data.question, messages)

    except Exception:
        logger.exception("OpenRouter 요청 실패")
        raise HTTPException(
            status_code = 502,
            detail = "AI 서비스 요청에 실패했습니다."
        )

    # 3. 성공한 경우에만 질문과 답변 저장
    save_exchange(user["username"], data.session_id, data.question, answer)
    logger.info("대화 저장 완료 session_id = %s", data.session_id)

    return {"answer": answer}

@app.post("/ask-stream")
async def ask_stream(request: Request, data: ChatRequest, user: dict = Depends(get_current_user)):
    messages = get_messages(user["username"], data.session_id)
    charge(request, user, 1)
    gen = stream_ai_response(user["username"], data.session_id, data.question, messages)

    try:
        first = await anext(gen)
    
    except StopAsyncIteration:
        first = ""
    
    except Exception:
        raise HTTPException(
            status_code = 502,
            detail = "AI 서비스 요청에 실패했습니다."
        )

    async def stream_with_first():
        if first:
            yield first
        async for text in gen:
            yield text

    return StreamingResponse(stream_with_first(), media_type = "text/plain")        
    
@app.post("/ask-doc")
def ask_doc(request: Request, data: ChatRequest, user: dict = Depends(get_current_user)):
    history = get_messages(user["username"], data.session_id)
    # 이전 대화가 있으면 질문을 다시 쓰는 호출이 한 번 더 있다
    charge(request, user, 2 if history else 1)
    # 회원은 자기 문서만, 게스트는 기본 문서와 자기가 올린 문서를 검색한다
    owner = [BASE_USER, user["username"]] if is_guest(user["username"]) else user["username"]
    try:
        result = answer_with_rag(data.question, collection, history, owner)
    
    except Exception:
        logger.exception("RAG 요청 실패")
        raise HTTPException(
            status_code = 502,
            detail = "문서 질의에 실패했습니다."
        )
    save_exchange(user["username"], data.session_id, data.question, result["answer"], result["sources"])
    return {"answer": result["answer"], "sources": result["sources"]}

@app.post("/ask-agent")
def ask_agent(request: Request, data: ChatRequest, user: dict = Depends(get_current_member)):
    history = get_messages(user["username"], data.session_id)
    charge(request, user, MAX_TOOL_ROUNDS)

    try:
        answer = answer_with_tools(data.question, history, collection, user["username"])
    except Exception:
        logger.exception("에이전트 요청 실패")
        raise HTTPException(status_code = 502, detail = "AI 서비스 요청에 실패했습니다.")
    
    save_exchange(user["username"], data.session_id, data.question, answer)
    return {"answer": answer}

@app.get("/usage")
def get_usage(request: Request, user: dict = Depends(get_current_user)):
    return {"remaining": remaining_calls(user["username"], client_ip(request))}

@app.get("/documents")
def get_documents(user: dict = Depends(get_current_user)):
    documents = [
        {"source": s, "title": s, "chunks": n, "base": False}
        for s, n in list_documents(collection, user["username"])
    ]
    if is_guest(user["username"]):
        documents += [
            {"source": s, "title": BASE_TITLES.get(s, s), "chunks": n, "base": True}
            for s, n in list_documents(collection, BASE_USER)
        ]
    return {"documents": documents}

@app.get("/documents/text")
def get_document_text(source: str, base: bool = False, user: dict = Depends(get_current_user)):
    # 기본 문서는 공개 자료라 누구나 읽을 수 있고, 그 외에는 자기 문서만 읽는다
    text = read_document_text(source, collection, BASE_USER if base else user["username"])
    if text is None:
        raise HTTPException(status_code = 404, detail = "문서를 찾을 수 없습니다.")
    return {"text": text}

@app.post("/documents")
def upload_document(request: Request, file: UploadFile = File(...), user: dict = Depends(get_current_user)):
    if not file.filename.endswith(".txt"):
        raise HTTPException(status_code = 400, detail = ".txt 파일만 업로드할 수 있습니다.")
    
    guest = is_guest(user["username"])
    max_bytes = MAX_GUEST_UPLOAD_BYTES if guest else MAX_UPLOAD_BYTES
    raw = file.file.read(max_bytes + 1)
    
    if len(raw) > max_bytes:
        detail = ("게스트는 100KB까지 올릴 수 있습니다. 가입하면 1MB까지 가능합니다." if guest
                  else "파일이 너무 큽니다. 최대 1MB까지 가능합니다.")
        raise HTTPException(status_code = 413, detail = detail)

    try:
        text = raw.decode("utf-8")

    except UnicodeDecodeError:
        raise HTTPException(status_code = 400, detail = "UTF-8 텍스트 파일만 가능합니다.")

    if not text.strip():
        raise HTTPException(status_code = 400, detail = "빈 파일입니다.")

    charge(request, user, 1)

    try:
        count = index_document(file.filename, text, collection, user["username"])
        if guest:
            # 게스트 문서는 1개만 둔다. 새 문서 색인이 끝난 뒤에 이전 문서를 지운다
            delete_other_documents(file.filename, collection, user["username"])

    except Exception:
        logger.exception("문서 색인 실패")
        raise HTTPException(status_code = 502, detail = "문서 색인에 실패했습니다.")

    return {"source": file.filename, "chunks": count}

@app.delete("/sessions/{session_id}")
def delete_session(session_id: str, user: dict = Depends(get_current_user)):
    if session_id not in get_sessions(user["username"]):
        raise HTTPException(
            status_code=404,
            detail="세션을 찾을 수 없습니다."
            )
        
    delete_messages(user["username"], session_id)

    return {"message": "해당 세션 삭제 성공"}

@app.get("/sessions")
def list_sessions(user: dict = Depends(get_current_user)):
    return {"sessions": get_sessions(user["username"])}

@app.get("/sessions/{session_id}/messages")
def list_messages(session_id: str, user: dict = Depends(get_current_user)):
    return {"messages": get_messages_with_sources(user["username"], session_id)}



