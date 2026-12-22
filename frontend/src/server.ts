const BASE = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");

// 무료 서버는 15분 동안 요청이 없으면 잠든다. 그보다 짧게 잡아 미리 확인한다
const AWAKE_FOR_MS = 10 * 60 * 1000;
const SHOW_NOTICE_AFTER_MS = 3000;
const GIVE_UP_AFTER_MS = 90 * 1000;
const ATTEMPT_TIMEOUT_MS = 15 * 1000;
const RETRY_DELAY_MS = 2000;

let lastResponseAt = 0;
let pending: Promise<void> | null = null;
let waking = false;
const listeners = new Set<() => void>();

function setWaking(value: boolean) {
  waking = value;
  listeners.forEach((notify) => notify());
}

export function subscribeWaking(notify: () => void) {
  listeners.add(notify);
  return () => {
    listeners.delete(notify);
  };
}
export const isWaking = () => waking;

async function pollHealth() {
  const startedAt = Date.now();
  const notice = setTimeout(() => setWaking(true), SHOW_NOTICE_AFTER_MS);
  try {
    while (Date.now() - startedAt < GIVE_UP_AFTER_MS) {
      try {
        const res = await fetch(`${BASE}/health`, {
          cache: "no-store",
          signal: AbortSignal.timeout(ATTEMPT_TIMEOUT_MS),
        });
        if (res.ok) {
          lastResponseAt = Date.now();
          return;
        }
      } catch {
        // 아직 깨어나는 중이므로 잠시 뒤 다시 확인한다
      }
      await new Promise((resolve) => setTimeout(resolve, RETRY_DELAY_MS));
    }
    throw new Error(
      "서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요."
    );
  } finally {
    clearTimeout(notice);
    setWaking(false);
  }
}

export function wakeServer(): Promise<void> {
  if (Date.now() - lastResponseAt < AWAKE_FOR_MS) return Promise.resolve();
  pending ??= pollHealth().finally(() => {
    pending = null;
  });
  return pending;
}

// 서버가 깨어난 것을 확인한 뒤 요청을 한 번만 보낸다.
// 질문이 중복 전송되지 않도록 요청 자체는 재시도하지 않는다
export async function request(path: string, init?: RequestInit) {
  await wakeServer();
  try {
    const res = await fetch(`${BASE}${path}`, init);
    lastResponseAt = Date.now();
    return res;
  } catch (e) {
    lastResponseAt = 0;
    throw e;
  }
}
