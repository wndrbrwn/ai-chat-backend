import { useState } from "react";
import * as api from "./api";
import Logo from "./Logo";

type Props = {
  notice: string;
  onSuccess: (guestDocs?: { source: string; chunks: number }[]) => void;
};

export default function Login({ notice, onSuccess }: Props) {
  const [tab, setTab] = useState<"login" | "signup">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(notice);
  const [busy, setBusy] = useState(false);
  const isSignup = tab === "signup";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      if (isSignup) await api.signup(username, password);
      await api.login(username, password);
      onSuccess();
    } catch (err) {
      // /login의 401은 만료가 아니라 잘못된 자격 증명이다
      setError(
        err instanceof api.UnauthorizedError
          ? "아이디 또는 비밀번호가 올바르지 않습니다."
          : api.errorMessage(err)
      );
      setBusy(false);
    }
  }

  async function enterAsGuest() {
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      onSuccess(await api.guestLogin());
    } catch (err) {
      setError(api.errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <section className="login-brand">
        <Logo />
        <h1>
          문서에 묻고,
          <br />
          <mark>근거까지</mark> 확인하세요
        </h1>
        <div className="page-art" aria-hidden="true">
          <i />
          <i />
          <i className="hit" />
          <i className="hit short" />
          <i />
          <i />
          <i className="short" />
        </div>
      </section>

      <section className="login-panel">
        <form onSubmit={submit}>
          <h2>{isSignup ? "계정 만들기" : "로그인"}</h2>
          <label>
            아이디
            <input
              name="username"
              autoComplete="username"
              required
              minLength={isSignup ? 3 : undefined}
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
            {isSignup && <small>3자 이상</small>}
          </label>
          <label>
            비밀번호
            <input
              type="password"
              name="password"
              autoComplete={isSignup ? "new-password" : "current-password"}
              required
              minLength={isSignup ? 8 : undefined}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            {isSignup && <small>8자 이상</small>}
          </label>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button className="primary" disabled={busy}>
            {busy ? "잠시만요…" : isSignup ? "가입하고 시작하기" : "로그인"}
          </button>
          <button
            type="button"
            className="guest"
            disabled={busy}
            onClick={enterAsGuest}
          >
            게스트로 체험
          </button>
          <p className="hint">
            {isSignup
              ? "데모 서버라 계정과 대화, 올린 문서는 서버가 재시작되면 사라져요."
              : "가입 없이 준비된 OpenRouter 문서에 바로 질문해 볼 수 있어요."}
          </p>
          <p className="switch">
            {isSignup ? "이미 계정이 있나요?" : "계정이 없나요?"}
            <button
              type="button"
              onClick={() => {
                setTab(isSignup ? "login" : "signup");
                setError("");
              }}
            >
              {isSignup ? "로그인" : "회원가입"}
            </button>
          </p>
        </form>
      </section>
    </div>
  );
}
