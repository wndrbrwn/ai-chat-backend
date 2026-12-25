import { useState } from "react";
import * as api from "./api";
import Logo from "./Logo";

type Props = {
  notice: string;
  // 게스트의 기록을 새 계정으로 옮겼으면 transferred가 true다
  onSuccess: (transferred: boolean) => void;
  // 게스트가 쓰던 중에 가입하러 왔을 때만 있다
  onCancel?: () => void;
};

export default function Login({ notice, onSuccess, onCancel }: Props) {
  const [tab, setTab] = useState<"login" | "signup">(
    onCancel ? "signup" : "login"
  );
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
      const transferred = isSignup && (await api.signup(username, password));
      await api.login(username, password);
      onSuccess(transferred);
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
      await api.guestLogin();
      onSuccess(false);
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
            onClick={onCancel ?? enterAsGuest}
          >
            {onCancel ? "게스트로 돌아가기" : "게스트로 체험"}
          </button>
          <p className="hint">
            {onCancel
              ? isSignup
                ? "지금까지의 대화와 올린 문서를 새 계정으로 옮겨드려요. 기본 문서 검색은 게스트에서만 할 수 있어요."
                : "기존 계정으로 로그인하면 게스트 대화와 문서는 옮겨지지 않아요."
              : isSignup
              ? "데모 서버라 계정과 대화, 올린 문서는 서버가 재시작되면 사라져요."
              : "가입 없이 준비된 문서에 질문하거나 내 TXT 파일을 올려 볼 수 있어요."}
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
