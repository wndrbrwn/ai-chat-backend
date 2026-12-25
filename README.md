# AI Chat Backend

FastAPI 기반 LLM 챗 서비스. 일반 대화(스트리밍)와 업로드 문서 기반 질의응답(RAG)을 지원하고, 사용자별로 대화와 문서를 분리합니다.

**[데모 열기](https://rag-chatbot-iota-henna.vercel.app)**: 가입 없이 "게스트로 체험"을 눌러 바로 질문할 수 있습니다. 무료 서버라 첫 접속은 최대 1분쯤 걸릴 수 있습니다.

문서에 질문하면 답변 아래에서 근거가 된 원문을 바로 확인할 수 있습니다.

![문서 질의: 답변과 펼친 근거 문서](docs/doc-qa.png)

| 로그인과 게스트 체험 | 일반 대화 |
| --- | --- |
| ![로그인 화면](docs/login.png) | ![일반 대화 화면](docs/chat.png) |

## 주요 기능

- 회원가입 / 로그인 (bcrypt 해시, JWT 인증), 주요 기능 API는 JWT 인증 필요 (회원가입·로그인·게스트 입장 제외)
- 일반 대화: OpenRouter LLM, 스트리밍 응답, 세션별 대화 저장·조회·삭제
- 문서 질의(RAG): .txt 업로드 → 청킹(600자/120자 겹침) → 임베딩 → ChromaDB 저장 → 상위 5개 청크 검색 → 답변 + 출처 표시
- 검색 품질 보정: 후속 질문을 독립 질문으로 재작성, 거리 임계값(1.5) 초과 시 "문서에서 찾을 수 없습니다" 반환
- 사용자별 격리: 대화(SQLite)와 문서(Chroma 메타데이터 필터)를 username 기준으로 분리
- 게스트 체험: 가입 없이 일반 대화, 기본 문서(`openrouter_*.txt`) 검색, 내 .txt 업로드(1개, 100KB) 가능
- 게스트 전환: 가입하면 게스트 때의 대화와 문서를 새 계정으로 이전 (저장된 벡터를 재사용해 임베딩 재호출 없음)
- 문서 원문 보기, 오늘 남은 AI 호출 횟수 표시
- 호출 제한: 사용자별·IP별·전체 하루 AI 호출 한도, 초과 시 429와 안내 문구
- 근거 패널: 답변에 쓰인 문서 조각의 원문을 펼쳐 확인, 대화를 다시 열어도 유지
- 서버 깨우기 안내: 무료 서버가 잠들어 있으면 상태를 확인하며 "서버 깨우는 중" 표시
- Tool Calling 기반 `/ask-agent` (실험적)

## 기술 스택

- Backend: Python, FastAPI, SQLite, ChromaDB, OpenAI SDK(OpenRouter), Pytest
- Frontend: React, TypeScript, Vite
- 임베딩: Text-embedding-3-small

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
  limits.py       # 하루 호출 한도
  seed.py         # 기본 문서 자동 색인
  export_seed.py  # 기본 문서 벡터 내보내기
  seed/
  eval/
  test_*.py
frontend/
  src/
    App.tsx
    api.ts
    server.ts     # 서버 깨우기 확인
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

### 환경변수

선택 항목과 기본값은 `.env.example`, `frontend/.env.example`에 있습니다.

| 이름 | 위치 | 설명 |
| --- | --- | --- |
| `OPENROUTER_API_KEY`, `JWT_SECRET` | 백엔드 | 필수 |
| `ALLOWED_ORIGINS` | 백엔드 | 허용할 프론트 주소, 쉼표로 구분 |
| `CHROMA_MODE` | 백엔드 | `persistent`(기본, 디스크 저장) 또는 `memory` |
| `CHROMA_PATH`, `DB_PATH` | 백엔드 | 저장 위치 |
| `DAILY_LIMIT_PER_USER`, `DAILY_LIMIT_PER_IP`, `DAILY_LIMIT_TOTAL` | 백엔드 | 하루 AI 호출 한도 (기본 10 / 20 / 45) |
| `CLIENT_IP_HEADER` | 백엔드 | 프록시 뒤에서 접속자 IP를 읽을 헤더 |
| `VITE_API_URL` | 프론트 | 백엔드 주소 (빌드 시 포함되므로 비밀 값 금지) |

한도는 질문 수가 아닌 호출 수로 셉니다: 일반 대화 1, 문서 질문 1(이어지는 질문은 2), 에이전트 3, 업로드 1.

### 기본 문서

서버는 시작할 때 `backend/seed/base_docs.json`의 미리 계산한 벡터로 기본 문서를 색인하므로 임베딩 API를 호출하지 않습니다. 기본 문서를 고쳤다면 앱에서 다시 업로드한 뒤 벡터를 내보냅니다.

```bash
cd backend && python export_seed.py <업로드한 사용자 이름>
```

## 배포

프론트엔드는 Vercel, 백엔드는 Render 무료 플랜 기준입니다.

| | Render (백엔드) | Vercel (프론트엔드) |
| --- | --- | --- |
| Root Directory | `backend` | `frontend` |
| 실행 방식 | Docker | Vite |
| 환경변수 | `OPENROUTER_API_KEY`, `JWT_SECRET`, `ALLOWED_ORIGINS`, `CHROMA_MODE=memory`, `CLIENT_IP_HEADER=CF-Connecting-IP` | `VITE_API_URL` |
| 상태 확인 | `/health` | - |

- `ALLOWED_ORIGINS`에는 Vercel 주소를, `VITE_API_URL`에는 Render 주소를 넣습니다.
- 하루 한도 집계는 서버가 재시작하면 초기화되므로 OpenRouter 키에도 사용 한도를 설정합니다.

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
- 위 표의 비교 문서: `openrouter_terms.txt` (`eval/compare.py`)

## 한계

- 평가셋이 20개로 작아 수치의 통계적 신뢰도가 낮음
- 무료 모델(`openrouter/free`) 사용으로 Tool Calling이 불안정하고, `/ask-agent`는 출처 표시와 거리 필터가 없음
- 액세스 토큰 만료 30분(게스트 24시간), 리프레시 토큰 없음, 토큰을 localStorage에 저장(XSS 위험)
- 스트리밍 도중 오류가 나면 연결만 끊김
- 무료 서버 배포에서는 재시작할 때 계정, 대화, 업로드 문서, 호출 한도 집계가 초기화됨
- 가입하지 않고 떠난 게스트의 대화와 문서를 지우는 작업이 없어, 디스크 저장 모드에서는 계속 쌓임
- 기본 문서는 게스트만 검색할 수 있어, 가입 후에는 기본 문서에 이어서 질문할 수 없음
- .txt 파일만 지원 (1MB 제한)
