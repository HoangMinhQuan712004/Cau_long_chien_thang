"use client";

import { useEffect, useRef, useState } from "react";

const HOUR_MS = 3600_000;

/**
 * Giờ server (ms), chạy tiếp từ `serverIso` của lần tải gần nhất (tránh lệch đồng hồ máy). Cập nhật mỗi `stepMs`
 * và đúng lúc sang giờ mới, để khung vừa kết thúc đóng lại ngay; `stepMs` null ⇒ đứng yên tới lần tải sau.
 */
export function useServerNow(serverIso: string, stepMs: number | null): number {
  const [nowMs, setNowMs] = useState(() => Date.parse(serverIso));
  // Độ lệch chỉ tính một lần cho mỗi `serverIso`: effect chạy lại (trang được hiện lại) không kéo giờ lùi về lúc tải
  const base = useRef<{ iso: string; offset: number } | null>(null);
  useEffect(() => {
    if (base.current?.iso !== serverIso) base.current = { iso: serverIso, offset: Date.parse(serverIso) - Date.now() };
    const { offset } = base.current;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = () => {
      const now = Date.now() + offset;
      setNowMs(now);
      if (stepMs !== null) timer = setTimeout(tick, Math.min(stepMs, HOUR_MS - (now % HOUR_MS)));
    };
    tick();
    return () => clearTimeout(timer);
  }, [serverIso, stepMs]);
  return nowMs;
}
