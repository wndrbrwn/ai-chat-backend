import { request } from "./server";

export type Source = { source: string; chunk: number; text: string };
export type Doc = {
  source: string;
  title: string;
  chunks: number;
  base: boolean;
};
export type Message = {
  role: "user" | "assistant";
  content: string;
  sources?: Source[];
};

export class UnauthorizedError extends Error {}

export function errorMessage(e: unknown): string {
  // fetch는 서버에 연결하지 못하면 TypeError를 던진다
  if (e instanceof TypeError)
    return "서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.";
  return e instanceof Error ? e.message : "알 수 없는 오류가 발생했습니다.";
}

export const hasToken = () => localStorage.getItem("token") !== null;
export const clearToken = () => {
  localStorage.removeItem("token");
  localStorage.removeItem("user");
};
export const getUser = () => localStorage.getItem("user") ?? "";

function authHeaders(): Record<string, string> {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function fail(res: Response, fallback: string): Promise<never> {
  if (res.status === 401) throw new UnauthorizedError("로그인이 필요합니다.");
  let message = fallback;
  try {
    const data = await res.json();
    if (typeof data.detail === "string") message = data.detail;
  } catch {
    // JSON 본문이 없으면 기본 메시지 사용
  }
  throw new Error(message);
}

// 게스트로 쓰던 중이면 토큰을 함께 보내 대화와 문서를 새 계정으로 옮긴다.
// 옮겼으면 true를 돌려준다
export async function signup(
  username: string,
  password: string
): Promise<boolean> {
  const guest_token = isGuest() ? localStorage.getItem("token") : null;
  const res = await request("/signup", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password, guest_token }),
  });
  if (!res.ok) {
    if (res.status === 422)
      throw new Error("아이디 3자 이상, 비밀번호 8자 이상이어야 합니다.");
    await fail(res, "회원가입에 실패했습니다.");
  }
  return (await res.json()).transferred;
}

export async function login(username: string, password: string) {
  // /login은 JSON이 아니라 form 형식(OAuth2PasswordRequestForm)을 받는다
  const res = await request("/login", {
    method: "POST",
    body: new URLSearchParams({ username, password }),
  });
  if (!res.ok) await fail(res, "로그인에 실패했습니다.");
  const data = await res.json();
  localStorage.setItem("token", data.access_token);
  localStorage.setItem("user", username);
}

const GUEST_PREFIX = "guest:";
export const isGuest = () => getUser().startsWith(GUEST_PREFIX);

export async function guestLogin() {
  const res = await request("/guest", { method: "POST" });
  if (!res.ok) await fail(res, "게스트 로그인에 실패했습니다.");
  const data = await res.json();
  localStorage.setItem("token", data.access_token);
  localStorage.setItem("user", data.username);
}

export async function getRemaining(): Promise<number> {
  const res = await request("/usage", { headers: authHeaders() });
  if (!res.ok) await fail(res, "남은 횟수를 불러오지 못했습니다.");
  return (await res.json()).remaining;
}

export async function listDocuments(): Promise<Doc[]> {
  const res = await request("/documents", { headers: authHeaders() });
  if (!res.ok) await fail(res, "문서 목록을 불러오지 못했습니다.");
  return (await res.json()).documents;
}

export async function getDocumentText(doc: Doc): Promise<string> {
  const query = new URLSearchParams({
    source: doc.source,
    base: String(doc.base),
  });
  const res = await request(`/documents/text?${query}`, {
    headers: authHeaders(),
  });
  if (!res.ok) await fail(res, "문서를 불러오지 못했습니다.");
  return (await res.json()).text;
}

export async function listSessions(): Promise<string[]> {
  const res = await request("/sessions", { headers: authHeaders() });
  if (!res.ok) await fail(res, "세션 목록을 불러오지 못했습니다.");
  return (await res.json()).sessions;
}

export async function getMessages(sessionId: string): Promise<Message[]> {
  const res = await request(
    `/sessions/${encodeURIComponent(sessionId)}/messages`,
    {
      headers: authHeaders(),
    }
  );
  if (!res.ok) await fail(res, "대화를 불러오지 못했습니다.");
  return (await res.json()).messages;
}

export async function deleteSession(sessionId: string) {
  const res = await request(`/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
    headers: authHeaders(),
  });
  if (!res.ok) await fail(res, "세션 삭제에 실패했습니다.");
}

export async function askStream(
  sessionId: string,
  question: string,
  onText: (text: string) => void
) {
  const res = await request("/ask-stream", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify({ session_id: sessionId, question }),
  });
  if (!res.ok) await fail(res, "AI 서비스 요청에 실패했습니다.");

  const reader = res.body!.getReader();
  const decoder = new TextDecoder();
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    onText(decoder.decode(value, { stream: true }));
  }
}

export async function askDoc(
  sessionId: string,
  question: string
): Promise<{ answer: string; sources: Source[] }> {
  const res = await request("/ask-doc", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify({ session_id: sessionId, question }),
  });
  if (!res.ok) await fail(res, "문서 질의에 실패했습니다.");
  return res.json();
}

export async function uploadDocument(file: File) {
  const form = new FormData();
  form.append("file", file); // Content-Type은 직접 지정하지 않음
  const res = await request("/documents", {
    method: "POST",
    headers: authHeaders(),
    body: form,
  });
  if (!res.ok) await fail(res, "문서 업로드에 실패했습니다.");
}
