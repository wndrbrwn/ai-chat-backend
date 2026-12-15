import { useEffect, useRef, useState } from "react";
import * as api from "./api";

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

export default function App() {
  const [loggedIn, setLoggedIn] = useState(api.hasToken());
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [sessions, setSessions] = useState<string[]>([]);
  const [sessionId, setSessionId] = useState<string>(crypto.randomUUID());
  const [messages, setMessages] = useState<UIMsg[]>([]);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<"chat" | "doc">("chat");
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [docs, setDocs] = useState<Doc[]>([]);
  const [menuOpen, setMenuOpen] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  function logout() {
    api.clearToken();
    setLoggedIn(false);
    setSessions([]);
    setMessages([]);
    setDocs([]);
    setSessionId(crypto.randomUUID());
  }

  function handleError(e: unknown) {
    if (e instanceof api.UnauthorizedError) {
      logout();
      setError("로그인이 만료되었습니다. 다시 로그인해 주세요.");
      return;
    }
    setError(
      e instanceof Error ? e.message : "알 수 없는 오류가 발생했습니다."
    );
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
    }
  }, [loggedIn]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function handleLogin() {
    setError("");
    try {
      await api.login(username, password);
      setPassword("");
      setLoggedIn(true);
    } catch (e) {
      handleError(e);
    }
  }

  async function handleSignup() {
    setError("");
    try {
      await api.signup(username, password);
      await api.login(username, password);
      setPassword("");
      setLoggedIn(true);
    } catch (e) {
      handleError(e);
    }
  }

  async function openSession(id: string) {
    setError("");
    setSessionId(id);
    setMenuOpen(false);
    try {
      setMessages(await api.getMessages(id));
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
      <div className="login">
        <h1 className="logo">AI CHAT</h1>
        <p className="muted">로그인하거나 새 계정을 만드세요</p>
        <input
          placeholder="아이디 (3자 이상)"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
        />
        <input
          type="password"
          placeholder="비밀번호 (8자 이상)"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && handleLogin()}
        />
        <div className="row">
          <button onClick={handleLogin}>로그인</button>
          <button className="secondary" onClick={handleSignup}>
            회원가입
          </button>
        </div>
        {error && <p className="error">{error}</p>}
      </div>
    );
  }

  return (
    <div className="app">
      <button className="menu-btn" onClick={() => setMenuOpen((v) => !v)}>
        ≡
      </button>

      <aside className={menuOpen ? "open" : ""}>
        <div className="logo small">AI CHAT</div>
        <button onClick={newChat}>+ 새 대화</button>

        <div className="section">대화</div>
        <ul className="sessions">
          {sessions.map((id) => (
            <li key={id} className={id === sessionId ? "active" : ""}>
              <span onClick={() => openSession(id)}>대화 {id.slice(0, 6)}</span>
              <button className="icon" onClick={() => removeSession(id)}>
                ×
              </button>
            </li>
          ))}
        </ul>

        <div className="section">문서 (이 브라우저에서 업로드)</div>
        <ul className="docs">
          {docs.length === 0 && <li className="muted">없음</li>}
          {docs.map((d) => (
            <li key={d.source}>
              <span title={d.source}>{d.source}</span>
              <em>{d.chunks}</em>
            </li>
          ))}
        </ul>

        <div className="who">{api.getUser()}</div>
        <button className="secondary" onClick={logout}>
          로그아웃
        </button>
      </aside>

      <main>
        <div className="messages">
          {messages.length === 0 && (
            <div className="hero">
              <div className="logo">■</div>
              <h2>무슨 얘기 있으신가요?</h2>
              <p className="muted">
                {mode === "doc"
                  ? "업로드한 문서에서 답을 찾아드려요"
                  : "일반 대화 모드"}
              </p>
            </div>
          )}
          {messages.map((m, i) => (
            <div key={i} className={`msg ${m.role}`}>
              {m.content}
              {m.sources && m.sources.length > 0 && (
                <div className="sources">
                  {m.sources.map((s) => (
                    <span key={`${s.source}#${s.chunk}`} className="chip">
                      {s.source} #{s.chunk}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}
          <div ref={bottomRef} />
        </div>

        {error && <p className="error">{error}</p>}

        <div className="composer">
          <div className="modes">
            <button
              className={mode === "chat" ? "tab on" : "tab"}
              onClick={() => setMode("chat")}
            >
              일반
            </button>
            <button
              className={mode === "doc" ? "tab on" : "tab"}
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
            className="secondary"
            disabled={uploading}
            onClick={() => fileRef.current?.click()}
            title="TXT 업로드 (최대 1MB)"
          >
            {uploading ? "…" : "+ TXT"}
          </button>
          <input
            placeholder="메시지를 입력하세요"
            value={input}
            disabled={loading}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) =>
              e.key === "Enter" && !e.nativeEvent.isComposing && send()
            }
          />
          <button onClick={send} disabled={loading}>
            전송
          </button>
        </div>
      </main>
    </div>
  );
}
