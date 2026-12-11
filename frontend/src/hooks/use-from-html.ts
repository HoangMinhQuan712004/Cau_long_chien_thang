"use client";

import { useState, useSyncExternalStore } from "react";

const subscribe = () => () => {};

/** true ⇒ lần dựng này là hydrate HTML server vừa gửi; false ⇒ chuyển trang trong app (dữ liệu kèm theo có thể là bản trình duyệt đã giữ). */
export function useFromHtml(): boolean {
  const hydrating = useSyncExternalStore(subscribe, () => false, () => true);
  return useState(hydrating)[0];
}

/** false ⇒ HTML đã hiện nhưng JS chưa chạy tới đây: bấm chưa ăn. Chuyển trang trong app thì true ngay. */
export function useHydrated(): boolean {
  return useSyncExternalStore(subscribe, () => true, () => false);
}

/** Trình duyệt nhận xong HTML cách đây bao lâu (ms). Máy yếu / mạng chậm: JS chạy được sau HTML vài giây. */
export function htmlAgeMs(): number {
  const nav = performance.getEntriesByType("navigation")[0];
  // responseEnd = 0: HTML còn đang chảy về ⇒ coi như vừa nhận
  return nav instanceof PerformanceNavigationTiming && nav.responseEnd > 0 ? performance.now() - nav.responseEnd : 0;
}
