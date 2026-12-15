# AI Chat Backend

FastAPI 기반 LLM 챗 서비스. 일반 대화(스트리밍)와 업로드 문서 기반 질의응답(RAG)을 지원하고, 사용자별로 대화와 문서를 분리합니다.

![login](docs/login.png)
![chat](docs/chat.png)
![doc-qa](docs/doc-qa.png)

## 주요 기능

- 회원가입 / 로그인 (bcrypt 해시, JWT 인증), 주요 기능 API는 JWT 인증 필요 (회원가입·로그인 제외)
- 일반 대화: OpenRouter LLM, 스트리밍 응답, 세션별 대화 저장·조회·삭제
- 문서 질의(RAG): .txt 업로드 → 청킹(600자/120자 겹침) → 임베딩 → ChromaDB 저장 → 상위 5개 청크 검색 → 답변 + 출처 표시
- 검색 품질 보정: 후속 질문을 독립 질문으로 재작성, 거리 임계값(1.5) 초과 시 "문서에서 찾을 수 없습니다" 반환
- 사용자별 격리: 대화(SQLite)와 문서(Chroma 메타데이터 필터)를 username 기준으로 분리
- Tool Calling 기반 `/ask-agent` (실험적)

## 기술 스택

- Backend: Python, FastAPI, SQLite, ChromaDB, OpenAI SDK(OpenRouter), Pytest
- Frontend: React, TypeScript, Vite
- 임베딩: openai/text-embedding-3-small

## 구조

```mermaid
flowchart LR
  FE[React/TS] -->|JWT| API[FastAPI]
  API --> DB[(SQLite: 대화·사용자)]
  API --> VDB[(ChromaDB: 문서 청크)]
  API --> LLM[OpenRouter LLM]
```

```text
backend/
  main.py
  rag.py
  database.py
  auth.py
  eval/
  test_*.py
frontend/
  src/
    App.tsx
    api.ts
```

## 실행

`backend/.env` 파일에 다음 환경변수를 설정합니다.

```env
OPENROUTER_API_KEY=your_api_key
JWT_SECRET=your_secret_key
```

```bash
# backend/
cd backend
pip install -r requirements.txt
uvicorn main:app --reload

# frontend/ (새 터미널에서 실행)
cd frontend
npm install
npm run dev
```

테스트: `backend/`에서 `pytest -q`

### Docker로 백엔드 실행

`backend/.env`를 만든 뒤 저장소 루트에서 실행합니다.

```bash
docker compose up --build
```

- API 문서: http://localhost:8000/docs
- SQLite와 ChromaDB는 Docker 볼륨에 저장되어 컨테이너를 재시작해도 유지됩니다.
- 프론트엔드는 별도로 `frontend/`에서 `npm install && npm run dev`로 실행합니다.

## 검색 평가

질문-근거 문장 20개의 골든셋으로 hit rate@k 측정 (정답 근거 문장이 상위 k개 청크에 포함되는지).

| 청크 크기/겹침 | 청크 수 |  @1 |  @3 |  @5 |  @8 |
| -------------- | ------: | --: | --: | --: | --: |
| 200/40         |     355 | 30% | 40% | 45% | 60% |
| 400/80         |     178 | 35% | 55% | 65% | 70% |
| 600/120        |     119 | 35% | 65% | 75% | 75% |
| 1000/200       |      71 | 25% | 60% | 70% | 70% |

- 현재 설정: 600/120, top-5. 선택 이유: @5와 @8에서 가장 높은 적중률(75%)을 기록해 검색 성능과 청크 수의 균형이 좋았음.
- 거리 임계값 1.5: 문서 내 질문 최대 거리 1.251 / 문서 밖 질문 최소 거리 1.492 (`distances.py`). 문서 밖 질문 중 임계값보다 낮은 값도 있어 완벽하게 구분되지는 않음.
- 평가 문서: `openrouter_api_quickstart.txt`, `openrouter_faq_billing.txt`, `openrouter_faq_general.txt`, `openrouter_terms.txt`

## 한계

- 평가셋이 20개로 작아 수치의 통계적 신뢰도가 낮음
- 무료 모델(`openrouter/free`) 사용으로 Tool Calling이 불안정하고, `/ask-agent`는 출처 표시와 거리 필터가 없음
- 액세스 토큰 만료 30분, 리프레시 토큰 없음, 토큰을 localStorage에 저장(XSS 위험)
- 스트리밍 도중 오류가 나면 연결만 끊김
- .txt 파일만 지원 (1MB 제한)
