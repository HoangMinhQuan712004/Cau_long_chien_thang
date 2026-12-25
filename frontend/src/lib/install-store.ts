// Trạng thái "Tải app" ở trình duyệt: giữ sự kiện cài của Android, mốc ẩn trên máy này, bảng hướng dẫn đang mở.
// captureInstallEvents() gọi từ instrumentation-client.ts: `beforeinstallprompt` có thể bắn trước khi React dựng xong.

import { useSyncExternalStore } from "react";
import { isStandaloneApp } from "@/lib/device";
import { INSTALLED, installTarget, showInstallBar, SNOOZE_MS, type InstallTarget } from "@/lib/install";

type InstallPromptEvent = Event & { prompt: () => Promise<unknown>; userChoice: Promise<{ outcome: "accepted" | "dismissed" }> };

const KEY = "wk-install-off";
let promptEvent: InstallPromptEvent | null = null;
let guideOpen = false;
let prompting = false; // hộp cài của máy đang mở
// Trình duyệt chặn bộ nhớ ⇒ chỉ nhớ tới khi tải lại trang
let memory = 0;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

let target: InstallTarget | null | undefined;
function currentTarget(): InstallTarget | null {
  if (target === undefined) target = installTarget(navigator.userAgent, navigator.maxTouchPoints, window.matchMedia("(pointer: coarse)").matches);
  return target;
}

function hiddenUntil(): number {
  try {
    return Math.max(memory, Number(localStorage.getItem(KEY)) || 0);
  } catch {
    return memory;
  }
}

function hideUntil(until: number) {
  memory = Math.max(hiddenUntil(), until); // không rút ngắn mốc "đã cài"
  try {
    localStorage.setItem(KEY, String(memory));
  } catch {
    // không lưu được thì lần tải sau mời lại
  }
  emit();
}

export const snoozeInstall = () => hideUntil(Date.now() + SNOOZE_MS);

export function captureInstallEvents() {
  window.addEventListener("beforeinstallprompt", (e) => {
    // Máy tính, quản trị và TV: để nguyên cách mời mặc định của trình duyệt
    if (!currentTarget()) return;
    if (!/^\/(admin|tv)(\/|$)/.test(window.location.pathname)) e.preventDefault();
    promptEvent = e as InstallPromptEvent;
  });
  window.addEventListener("appinstalled", () => {
    promptEvent = null;
    hideUntil(INSTALLED);
  });
}

function setGuide(open: boolean) {
  guideOpen = open;
  emit();
}

/** Gọi ngay trong lần bấm: Android có hộp cài của máy thì mở hộp đó, còn lại mở bảng hướng dẫn. */
export async function openInstall() {
  if (prompting) return;
  const event = promptEvent;
  if (!event) return setGuide(true);
  promptEvent = null; // mỗi sự kiện chỉ mở được một lần
  prompting = true;
  try {
    await event.prompt();
    const { outcome } = await event.userChoice;
    hideUntil(outcome === "accepted" ? INSTALLED : Date.now() + SNOOZE_MS);
  } catch {
    setGuide(true);
  } finally {
    prompting = false;
  }
}

/** Đóng bảng hướng dẫn: web không biết khách đã thêm hay chưa nên cũng ẩn 14 ngày. */
export function closeGuide() {
  if (!guideOpen) return;
  guideOpen = false;
  snoozeInstall();
}

function subscribe(onChange: () => void) {
  listeners.add(onChange);
  window.addEventListener("storage", onChange);
  return () => {
    listeners.delete(onChange);
    window.removeEventListener("storage", onChange);
  };
}

/** Điện thoại / máy tính bảng đang xem trong trình duyệt (chưa mở từ app). null ở server và khi không được mời. */
export const useInstallTarget = () => useSyncExternalStore(subscribe, () => (isStandaloneApp() ? null : currentTarget()), () => null);

export const useInstallBar = (pathname: string) =>
  useSyncExternalStore(
    subscribe,
    () => showInstallBar({ target: currentTarget(), standalone: isStandaloneApp(), pathname, hiddenUntil: hiddenUntil(), now: Date.now() }),
    () => false,
  );

export const useInstallGuideOpen = () => useSyncExternalStore(subscribe, () => guideOpen, () => false);
