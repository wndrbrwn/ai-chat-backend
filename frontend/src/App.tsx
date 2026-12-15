import { useEffect, useRef, useState } from "react";
import * as api from "./api";

export default function App() {
  const [loggedIn, setLoggedIn] = useState(api.hasToken());
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [sessions, setSessions] = useState<string[]>([]);
  const [sessionId, setSessionId] = useState<string>(crypto.randomUUID());
  const [messages, setMessages] = useState<api.Message[]>([]);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<"chat" | "doc">("chat");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [uploadStatus, setUploadStatus] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);

  function logout() {
    api.clearToken();
    setLoggedIn(false);
    setSessions([]);
    setMessages([]);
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
    if (loggedIn) refreshSessions();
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

  function appendToLast(text: string) {
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      return [...prev.slice(0, -1), { ...last, content: last.content + text }];
    });
  }

  async function handleUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const input = e.target;
    const file = input.files?.[0];
    if (!file) return;

    setUploadStatus("업로드 중...");
    try {
      const r = await api.uploadDocument(file);
      setUploadStatus(`${r.source}: ${r.chunks}개 청크 색인 완료`);
    } catch (err) {
      if (err instanceof api.UnauthorizedError) {
        handleError(err);
        return;
      }
      setUploadStatus(err instanceof Error ? err.message : "업로드 실패");
    } finally {
      input.value = "";
    }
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
        await api.askStream(sessionId, question, appendToLast);
      } else {
        const r = await api.askDoc(sessionId, question);
        const src = r.sources.length
          ? "\n\n출처: " +
            r.sources.map((s) => `${s.source}#${s.chunk}`).join(", ")
          : "";
        appendToLast(r.answer + src);
      }
      await refreshSessions();
    } catch (e) {
      // 응답이 비어 있는 말풍선은 제거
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
        <h1>AI Chat</h1>
        <input
          placeholder="아이디"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
        />
        <input
          type="password"
          placeholder="비밀번호"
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
      <aside>
        <button onClick={newChat}>+ 새 대화</button>
        <ul>
          {sessions.map((id) => (
            <li key={id} className={id === sessionId ? "active" : ""}>
              <span onClick={() => openSession(id)}>{id.slice(0, 8)}</span>
              <button className="icon" onClick={() => removeSession(id)}>
                ×
              </button>
            </li>
          ))}
        </ul>
        <button className="secondary" onClick={logout}>
          로그아웃
        </button>
      </aside>

      <main>
        <div className="messages">
          {messages.map((m, i) => (
            <div key={i} className={`msg ${m.role}`}>
              {m.content}
            </div>
          ))}
          <div ref={bottomRef} />
        </div>
        {error && <p className="error">{error}</p>}
        {mode === "doc" && (
          <div className="upload">
            <input type="file" accept=".txt" onChange={handleUpload} />
            {uploadStatus && <p>{uploadStatus}</p>}
          </div>
        )}
        <div className="composer">
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value as "chat" | "doc")}
          >
            <option value="chat">일반 대화</option>
            <option value="doc">문서 질의</option>
          </select>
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
