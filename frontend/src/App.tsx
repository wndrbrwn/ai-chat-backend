import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import * as api from "./api";
import DocViewer from "./DocViewer";
import Icon from "./Icon";
import Login from "./Login";
import Logo from "./Logo";
import Sources from "./Sources";

type UIMsg = api.Message;
// 백엔드가 답을 찾지 못했을 때의 문구. 이때는 근거를 보여주지 않는다
const NOT_FOUND = "문서에서 찾을 수 없습니다";

// 모두 기본 문서에 답이 있는 질문이다
const EXAMPLES = [
  "크레딧을 환불받을 수 있나요?",
  "내 프롬프트가 로그에 저장되나요?",
  "무료 요금제는 하루에 몇 번 요청할 수 있나요?",
  "크레딧에도 유효기간이 있나요?",
];

// 백엔드는 세션 제목을 주지 않으므로 첫 질문을 이 브라우저에 기억해 둔다
type Titles = Record<string, string>;
const titlesKey = (user = api.getUser()) => `titles:${user}`;
const loadTitles = (): Titles => {
  try {
    return JSON.parse(localStorage.getItem(titlesKey()) ?? "{}");
  } catch {
    return {};
  }
};

export default function App() {
  const [loggedIn, setLoggedIn] = useState(api.hasToken());
  const [sessions, setSessions] = useState<string[]>([]);
  const [sessionId, setSessionId] = useState<string>(crypto.randomUUID());
  const [messages, setMessages] = useState<UIMsg[]>([]);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<"chat" | "doc">(
    api.isGuest() ? "doc" : "chat"
  );
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [docs, setDocs] = useState<api.Doc[]>([]);
  const [viewing, setViewing] = useState<api.Doc | null>(null);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [joining, setJoining] = useState(false);
  const [titles, setTitles] = useState<Titles>(loadTitles);
  const [menuOpen, setMenuOpen] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  function logout() {
    if (api.isGuest()) {
      // 게스트는 매번 새 계정이므로 이 브라우저에 남긴 기록도 지운다
      localStorage.removeItem(titlesKey());
    }
    api.clearToken();
    setLoggedIn(false);
    setJoining(false);
    setViewing(null);
    setRemaining(null);
    setSessions([]);
    setMessages([]);
    setDocs([]);
    setTitles({});
    setMenuOpen(false);
    setSessionId(crypto.randomUUID());
  }

  function handleError(e: unknown) {
    if (e instanceof api.UnauthorizedError) {
      logout();
      setError("로그인이 만료되었습니다. 다시 로그인해 주세요.");
      return;
    }
    setError(api.errorMessage(e));
  }

  function saveTitles(next: Titles) {
    setTitles(next);
    localStorage.setItem(titlesKey(), JSON.stringify(next));
  }

  function rememberTitle(id: string, question?: string) {
    if (!question || titles[id]) return;
    saveTitles({ ...titles, [id]: question.slice(0, 60) });
  }

  async function refreshSessions() {
    try {
      setSessions(await api.listSessions());
    } catch (e) {
      handleError(e);
    }
  }

  async function refreshDocs() {
    try {
      setDocs(await api.listDocuments());
    } catch (e) {
      handleError(e);
    }
  }

  async function refreshRemaining() {
    try {
      setRemaining(await api.getRemaining());
    } catch {
      // 안내용 숫자라 불러오지 못하면 숨기기만 한다
      setRemaining(null);
    }
  }

  function refreshAll() {
    refreshSessions();
    refreshDocs();
    refreshRemaining();
  }

  // 로그인된 채로 페이지를 열었을 때 한 번 불러온다. 이후 로그인은 enter가 처리한다
  useEffect(() => {
    if (!loggedIn) return;
    // 상태는 모두 응답을 받은 뒤에 바뀐다
    // eslint-disable-next-line react-hooks/set-state-in-effect
    refreshAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function enter(previousUser: string, transferred: boolean) {
    const previousKey = titlesKey(previousUser);
    if (previousUser && previousUser !== api.getUser()) {
      const previousTitles = localStorage.getItem(previousKey);
      if (transferred && previousTitles)
        localStorage.setItem(titlesKey(), previousTitles);
      localStorage.removeItem(previousKey);
    }
    // 기록을 옮겼으면 보던 대화를 그대로 이어간다
    if (!transferred) {
      newChat();
      setMode(api.isGuest() ? "doc" : "chat");
    }
    setError("");
    setJoining(false);
    setTitles(loadTitles());
    setLoggedIn(true);
    refreshAll();
  }

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [messages]);

  // 내용에 맞춰 입력창 높이 조절
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [input]);

  async function openSession(id: string) {
    setError("");
    setSessionId(id);
    setMenuOpen(false);
    try {
      const history = await api.getMessages(id);
      setMessages(history);
      rememberTitle(id, history.find((m) => m.role === "user")?.content);
    } catch (e) {
      handleError(e);
    }
  }

  function newChat() {
    setSessionId(crypto.randomUUID());
    setMessages([]);
    setError("");
    setMenuOpen(false);
  }

  async function removeSession(id: string) {
    try {
      await api.deleteSession(id);
      const rest = { ...titles };
      delete rest[id];
      saveTitles(rest);
      if (id === sessionId) newChat();
      await refreshSessions();
    } catch (e) {
      handleError(e);
    }
  }

  async function handleUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setError("");
    setUploading(true);
    try {
      await api.uploadDocument(file);
      setMode("doc");
      await refreshDocs();
    } catch (err) {
      handleError(err);
    } finally {
      setUploading(false);
      refreshRemaining();
    }
  }

  function patchLast(patch: Partial<UIMsg>, append = false) {
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      if (!last) return prev;
      const content =
        append && patch.content !== undefined
          ? last.content + patch.content
          : patch.content ?? last.content;
      return [...prev.slice(0, -1), { ...last, ...patch, content }];
    });
  }

  async function send(text = input) {
    const question = text.trim();
    if (!question || loading) return;

    setInput("");
    setError("");
    setLoading(true);
    rememberTitle(sessionId, question);
    setMessages((prev) => [
      ...prev,
      { role: "user", content: question },
      { role: "assistant", content: "" },
    ]);

    try {
      if (mode === "chat") {
        await api.askStream(sessionId, question, (t) =>
          patchLast({ content: t }, true)
        );
      } else {
        const r = await api.askDoc(sessionId, question);
        patchLast({ content: r.answer, sources: r.sources });
      }
      await refreshSessions();
    } catch (e) {
      setMessages((prev) =>
        prev[prev.length - 1]?.content === "" ? prev.slice(0, -1) : prev
      );
      handleError(e);
    } finally {
      setLoading(false);
      refreshRemaining();
    }
  }

  if (!loggedIn || joining) {
    const previousUser = api.getUser();
    return (
      <Login
        key={joining ? "join" : "login"}
        notice={joining ? "" : error}
        onSuccess={(transferred) => enter(previousUser, transferred)}
        onCancel={joining ? () => setJoining(false) : undefined}
      />
    );
  }

  const guest = api.isGuest();
  const user = guest ? "게스트" : api.getUser();
  const empty = messages.length === 0;
  const titleOf = (id: string) => titles[id] ?? `대화 ${id.slice(0, 6)}`;
  const docTitleOf = (source: string) =>
    docs.find((d) => d.source === source)?.title ?? source;
  const hasOwnDoc = docs.some((d) => !d.base);

  function openJoin() {
    setMenuOpen(false);
    setJoining(true);
  }

  return (
    <div className="app">
      {menuOpen && <div className="scrim" onClick={() => setMenuOpen(false)} />}

      <aside id="sidebar" className={menuOpen ? "open" : ""}>
        <div className="aside-head">
          <Logo />
          <button
            className="ghost mobile-only"
            aria-label="메뉴 닫기"
            onClick={() => setMenuOpen(false)}
          >
            <Icon name="close" />
          </button>
        </div>

        <button className="new-chat" onClick={newChat} disabled={loading}>
          <Icon name="plus" />새 대화
        </button>

        <h2>대화</h2>
        <ul className="sessions">
          {sessions.length === 0 && (
            <li className="none">아직 나눈 대화가 없어요</li>
          )}
          {sessions.map((id) => (
            <li key={id} className={id === sessionId ? "active" : ""}>
              <button
                className="session"
                title={titleOf(id)}
                aria-current={id === sessionId ? "true" : undefined}
                disabled={loading}
                onClick={() => openSession(id)}
              >
                {titleOf(id)}
              </button>
              <button
                className="ghost remove"
                aria-label={`${titleOf(id)} 삭제`}
                disabled={loading}
                onClick={() => removeSession(id)}
              >
                <Icon name="trash" />
              </button>
            </li>
          ))}
        </ul>

        <h2>문서</h2>
        <ul className="docs">
          {docs.length === 0 && (
            <li className="none">{guest ? "문서를 불러오지 못했어요" : "아직 올린 문서가 없어요"}</li>
          )}
          {docs.map((d) => (
            <li key={`${d.base}:${d.source}`}>
              <button title={`${d.title} 원문 보기`} onClick={() => setViewing(d)}>
                <Icon name="file" />
                <span>{d.title}</span>
                {guest && !d.base && <small>내 문서</small>}
              </button>
            </li>
          ))}
        </ul>

        {guest && (
          <button className="join" onClick={openJoin} disabled={loading || uploading}>
            가입하고 이어서 쓰기
          </button>
        )}

        <div className="account">
          <span className="avatar" aria-hidden="true">
            {user.slice(0, 1).toUpperCase()}
          </span>
          <span className="name">{user}</span>
          <button
            className="ghost"
            aria-label="로그아웃"
            title="로그아웃"
            onClick={logout}
          >
            <Icon name="logout" />
          </button>
        </div>
      </aside>

      <main className={empty ? "empty" : ""}>
        <header className="topbar mobile-only">
          <button
            className="ghost"
            aria-label="메뉴 열기"
            aria-expanded={menuOpen}
            aria-controls="sidebar"
            onClick={() => setMenuOpen(true)}
          >
            <Icon name="menu" />
          </button>
          <span>{empty ? "새 대화" : titleOf(sessionId)}</span>
          {guest && (
            <button className="join-small" onClick={openJoin} disabled={loading || uploading}>
              가입
            </button>
          )}
        </header>

        {empty ? (
          <div className="hero">
            <h1>
              {mode === "doc" ? (
                <>
                  문서에서 <mark>무엇을</mark> 찾아볼까요?
                </>
              ) : (
                "무엇이 궁금하세요?"
              )}
            </h1>
            <p>
              {guest && mode === "doc"
                ? "여러 AI 모델을 하나의 API로 쓰는 서비스, OpenRouter의 문서를 준비해 뒀어요. 내 TXT 파일을 올려서 물어봐도 돼요."
                : mode === "doc"
                ? "올려둔 문서에서 답을 찾고, 근거가 된 부분을 함께 보여드려요."
                : "자유롭게 대화하거나, 문서 모드로 바꿔 내 자료에 질문해 보세요."}
            </p>
            {guest && mode === "doc" && (
              <ul className="examples" aria-label="예시 질문">
                {EXAMPLES.map((q) => (
                  <li key={q}>
                    <button onClick={() => send(q)}>{q}</button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        ) : (
          <div className="messages">
            <div className="thread">
              {messages.map((m, i) => (
                <div key={i} className={`msg ${m.role}`}>
                  {m.role === "user" ? (
                    m.content
                  ) : m.content === "" ? (
                    <div className="thinking" role="status">
                      <span>답변을 준비하고 있어요</span>
                      <i />
                      <i />
                    </div>
                  ) : (
                    <Markdown
                      remarkPlugins={[remarkGfm]}
                      components={{
                        a: ({ href, children }) => (
                          <a href={href} target="_blank" rel="noreferrer">
                            {children}
                          </a>
                        ),
                        table: ({ children }) => (
                          <div className="table-wrap">
                            <table>{children}</table>
                          </div>
                        ),
                      }}
                    >
                      {m.content}
                    </Markdown>
                  )}
                  {m.sources && !m.content.startsWith(NOT_FOUND) && (
                    <Sources items={m.sources} titleOf={docTitleOf} />
                  )}
                </div>
              ))}
              <div ref={bottomRef} />
            </div>
          </div>
        )}

        <div className="dock">
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <div className="composer">
            <textarea
              ref={inputRef}
              rows={1}
              maxLength={1000}
              aria-label="메시지"
              placeholder={
                mode === "doc" ? "문서에 대해 질문하세요" : "메시지를 입력하세요"
              }
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  send();
                }
              }}
            />
            <div className="tools">
              <div className="modes" role="group" aria-label="대화 모드">
                <button
                  aria-pressed={mode === "chat"}
                  onClick={() => setMode("chat")}
                >
                  일반
                </button>
                <button
                  aria-pressed={mode === "doc"}
                  onClick={() => setMode("doc")}
                >
                  문서
                </button>
              </div>
              <input
                ref={fileRef}
                type="file"
                accept=".txt"
                hidden
                onChange={handleUpload}
              />
              <button
                className="upload"
                disabled={uploading}
                onClick={() => fileRef.current?.click()}
                title={
                  guest
                    ? "TXT 파일 1개, 최대 100KB. 새로 올리면 이전 문서를 대신해요"
                    : "TXT 파일, 최대 1MB"
                }
              >
                <Icon name="file" />
                {uploading
                  ? "올리는 중…"
                  : guest && hasOwnDoc
                  ? "TXT 바꾸기"
                  : "TXT 올리기"}
              </button>
              <button
                className="send"
                aria-label="전송"
                onClick={() => send()}
                disabled={loading || !input.trim()}
              >
                <Icon name="send" />
              </button>
            </div>
          </div>
          {remaining !== null && (
            <p className="usage">
              {remaining === 0
                ? "오늘 쓸 수 있는 횟수를 모두 썼어요. 내일 다시 이용해 주세요."
                : `오늘 ${remaining}회 남음${
                    mode === "doc" ? " · 이어지는 문서 질문은 2회씩 줄어요" : ""
                  }`}
            </p>
          )}
        </div>
      </main>

      {viewing && (
        <DocViewer doc={viewing} onClose={() => setViewing(null)} />
      )}
    </div>
  );
}
