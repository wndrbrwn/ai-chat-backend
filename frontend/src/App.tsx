import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import * as api from "./api";
import Icon from "./Icon";
import Login from "./Login";
import Logo from "./Logo";

type UIMsg = api.Message & { sources?: api.Source[] };
type Doc = { source: string; chunks: number };

const docsKey = () => `docs:${api.getUser()}`;
const loadDocs = (): Doc[] => {
  try {
    return JSON.parse(localStorage.getItem(docsKey()) ?? "[]");
  } catch {
    return [];
  }
};

// 백엔드는 세션 제목을 주지 않으므로 첫 질문을 이 브라우저에 기억해 둔다
type Titles = Record<string, string>;
const titlesKey = () => `titles:${api.getUser()}`;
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
  const [docs, setDocs] = useState<Doc[]>([]);
  const [titles, setTitles] = useState<Titles>({});
  const [menuOpen, setMenuOpen] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  function logout() {
    if (api.isGuest()) {
      // 게스트는 매번 새 계정이므로 이 브라우저에 남긴 기록도 지운다
      localStorage.removeItem(docsKey());
      localStorage.removeItem(titlesKey());
    }
    api.clearToken();
    setLoggedIn(false);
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

  useEffect(() => {
    if (loggedIn) {
      refreshSessions();
      setDocs(loadDocs());
      setTitles(loadTitles());
    }
  }, [loggedIn]);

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
      const r = await api.uploadDocument(file);
      const next = [r, ...docs.filter((d) => d.source !== r.source)];
      setDocs(next);
      localStorage.setItem(docsKey(), JSON.stringify(next));
      setMode("doc");
    } catch (err) {
      handleError(err);
    } finally {
      setUploading(false);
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

  async function send() {
    const question = input.trim();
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
        const seen = new Set<string>();
        const sources = r.sources.filter((s) => {
          const k = `${s.source}#${s.chunk}`;
          if (seen.has(k)) return false;
          seen.add(k);
          return true;
        });
        patchLast({ content: r.answer, sources });
      }
      await refreshSessions();
    } catch (e) {
      setMessages((prev) =>
        prev[prev.length - 1]?.content === "" ? prev.slice(0, -1) : prev
      );
      handleError(e);
    } finally {
      setLoading(false);
    }
  }

  if (!loggedIn) {
    return (
      <Login
        notice={error}
        onSuccess={(guestDocs) => {
          setError("");
          if (guestDocs)
            localStorage.setItem(docsKey(), JSON.stringify(guestDocs));
          setMode(guestDocs ? "doc" : "chat");
          setLoggedIn(true);
        }}
      />
    );
  }

  const guest = api.isGuest();
  const user = guest ? "게스트" : api.getUser();
  const empty = messages.length === 0;
  const titleOf = (id: string) => titles[id] ?? `대화 ${id.slice(0, 6)}`;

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

        <h2
          title={
            guest ? undefined : "이 브라우저에서 업로드한 문서만 표시됩니다"
          }
        >
          {guest ? "기본 문서" : "문서"}
        </h2>
        <ul className="docs">
          {docs.length === 0 && (
            <li className="none">{guest ? "기본 문서를 불러오지 못했어요" : "이 브라우저에서 올린 문서가 없어요"}</li>
          )}
          {docs.map((d) => (
            <li key={d.source}>
              <Icon name="file" />
              <span title={d.source}>{d.source}</span>
              <small>{d.chunks}개 조각</small>
            </li>
          ))}
        </ul>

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
              {guest
                ? "준비된 OpenRouter 문서에서 답을 찾고, 근거가 된 부분을 함께 보여드려요."
                : mode === "doc"
                ? "올려둔 문서에서 답을 찾고, 근거가 된 부분을 함께 보여드려요."
                : "자유롭게 대화하거나, 문서 모드로 바꿔 내 자료에 질문해 보세요."}
            </p>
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
                  {m.sources && m.sources.length > 0 && (
                    <div className="sources">
                      <strong>근거</strong>
                      {m.sources.map((s) => (
                        <span key={`${s.source}#${s.chunk}`} className="chip">
                          {s.source} <b>#{s.chunk}</b>
                        </span>
                      ))}
                    </div>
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
              {guest ? (
                <span className="guest-note">
                  게스트는 기본 문서 검색만 할 수 있어요
                </span>
              ) : (
                <>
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
                    title="TXT 파일, 최대 1MB"
                  >
                    <Icon name="file" />
                    {uploading ? "올리는 중…" : "TXT 올리기"}
                  </button>
                </>
              )}
              <button
                className="send"
                aria-label="전송"
                onClick={send}
                disabled={loading || !input.trim()}
              >
                <Icon name="send" />
              </button>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
