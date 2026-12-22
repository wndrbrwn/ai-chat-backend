import { useEffect, useSyncExternalStore } from "react";
import { isWaking, subscribeWaking, wakeServer } from "./server";

export default function WakeNotice() {
  const waking = useSyncExternalStore(subscribeWaking, isWaking);

  // 사용자가 입력하는 동안 미리 깨워 둔다. 실패는 실제 요청에서 안내한다
  useEffect(() => {
    wakeServer().catch(() => {});
  }, []);

  return (
    <div className="wake" role="status">
      {waking && <p>서버 깨우는 중, 최대 1분</p>}
    </div>
  );
}
