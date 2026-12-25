"use client";

import { useEffect, useState } from "react";
import { nextReloadAt } from "@/lib/tv";

// Màn hình không người trông: giữ sáng, ẩn con trỏ, tự nhận bản mới mỗi đêm; điều khiển tivi đi giữa các nút.

const CURSOR_MS = 3000;

/** Giữ màn hình sáng (Wake Lock, nếu trình duyệt có). Trình duyệt tự nhả khi trang bị ẩn ⇒ xin lại lúc hiện trở lại. */
export function useKeepAwake() {
  useEffect(() => {
    if (!("wakeLock" in navigator)) return;
    let off = false;
    let lock: WakeLockSentinel | null = null;
    const request = async () => {
      if (document.hidden || (lock && !lock.released)) return;
      try {
        const got = await navigator.wakeLock.request("screen");
        if (off) void got.release();
        else lock = got;
      } catch {
        // pin yếu / bị chặn: màn hình theo cài đặt của máy
      }
    };
    const onVisible = () => void request();
    void request();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      off = true;
      document.removeEventListener("visibilitychange", onVisible);
      void lock?.release();
    };
  }, []);
}

/** Phím mũi tên của điều khiển tivi chuyển giữa các nút (Enter là bấm sẵn của nút). Chưa nút nào được chọn thì tới nút kỳ
 * đang xem. */
export function useArrowFocus() {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
      if (!step) return;
      const scope = document.querySelector("[data-tv] dialog[open]") ? "[data-tv] dialog[open]" : "[data-tv]"; // popup mở: chỉ đi trong popup
      const buttons = Array.from(document.querySelectorAll<HTMLButtonElement>(`${scope} button:not(:disabled)`));
      if (buttons.length === 0) return;
      e.preventDefault();
      const at = buttons.findIndex((b) => b === document.activeElement);
      const next = at < 0 ? (buttons.find((b) => b.ariaSelected === "true") ?? buttons[0]) : buttons[(at + step + buttons.length) % buttons.length];
      next.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

/** true sau 3 giây không di chuột. */
export function useIdleCursor(): boolean {
  const [idle, setIdle] = useState(false);
  useEffect(() => {
    let x = -1;
    let y = -1;
    let timer = window.setTimeout(() => setIdle(true), CURSOR_MS);
    const onMove = (e: MouseEvent) => {
      if (e.screenX === x && e.screenY === y) return; // trình duyệt tự bắn khi nội dung dưới con trỏ đổi
      x = e.screenX;
      y = e.screenY;
      setIdle(false);
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setIdle(true), CURSOR_MS);
    };
    window.addEventListener("mousemove", onMove);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("mousemove", onMove);
    };
  }, []);
  return idle;
}

/** Tải lại trang khi máy chủ web trả lời được; mất mạng / máy chủ đang tắt thì thôi (tải lại lúc đó là kẹt ở trang lỗi của
 * trình duyệt). Trả true khi đã gọi tải lại. */
export async function reloadIfUp(): Promise<boolean> {
  if (!navigator.onLine) return false;
  try {
    const res = await fetch(window.location.pathname, { cache: "no-store", credentials: "omit", signal: AbortSignal.timeout(15_000) });
    if (!res.ok) return false;
  } catch {
    return false;
  }
  window.location.reload();
  return true;
}

/** Tải lại trang lúc 04:00 giờ Việt Nam; chưa tải lại được thì giữ màn đang chạy, phút sau thử lại. */
export function useDailyReload() {
  useEffect(() => {
    let at = nextReloadAt(Date.now());
    let busy = false;
    const timer = window.setInterval(() => {
      if (busy || Date.now() < at) return;
      busy = true;
      void reloadIfUp().then((done) => {
        busy = false;
        if (done) at = nextReloadAt(Date.now());
      });
    }, 60_000);
    return () => window.clearInterval(timer);
  }, []);
}
