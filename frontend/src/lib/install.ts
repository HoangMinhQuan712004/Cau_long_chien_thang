// Mời cài web thành app: máy nào được mời, hướng dẫn nào, trang nào, khi nào ẩn. Chỉ hàm thuần, không đụng DOM.

import { isIOSDevice } from "./device";

export type InstallOs = "ios" | "android";
/** safari-new: iPhone Safari 26+ (nút "…" rồi Chia sẻ) · safari: iPhone cũ hơn, nút Chia sẻ ở thanh dưới · ipad: nút
 *  Chia sẻ ở góc trên · chrome: Chia sẻ ở thanh địa chỉ · android: menu trình duyệt · in-app: trình duyệt trong app khác,
 *  phải mở ra ngoài trước. */
export type InstallGuide = "safari-new" | "safari" | "ipad" | "chrome" | "android" | "in-app";
export type InstallTarget = { os: InstallOs; guide: InstallGuide };

// Zalo, Facebook / Messenger, Instagram, TikTok, app Google; "; wv)" = khung web của app Android bất kỳ
const IN_APP = /Zalo|FBAN|FBAV|FB_IAB|Instagram|musical_ly|BytedanceWebview|TikTok|\btrill_|GSA\/|; wv\)/i;

/** null = không phải điện thoại / máy tính bảng. `coarsePointer`: trỏ chính là ngón tay. */
export function installTarget(ua: string, maxTouchPoints: number, coarsePointer: boolean): InstallTarget | null {
  if (isIOSDevice(ua, maxTouchPoints)) return { os: "ios", guide: iosGuide(ua) };
  // Máy tính bảng Android để "trang cho máy tính" báo là Linux
  const tablet = /Linux x86_64|Linux aarch64/.test(ua) && maxTouchPoints > 1 && coarsePointer;
  if (!/Android/.test(ua) && !tablet) return null;
  return { os: "android", guide: IN_APP.test(ua) ? "in-app" : "android" };
}

function iosGuide(ua: string): InstallGuide {
  if (IN_APP.test(ua)) return "in-app";
  if (/CriOS|FxiOS|EdgiOS|OPT\//.test(ua)) return "chrome";
  // Khung web trong app lạ không tự xưng là Safari
  if (!/Safari\//.test(ua)) return "in-app";
  if (!/iPhone|iPod/.test(ua)) return "ipad";
  // iOS 26 giữ nguyên "OS 18_x" trong UA ⇒ nhìn phiên bản Safari
  return Number(ua.match(/Version\/(\d+)/)?.[1] ?? 0) >= 26 ? "safari-new" : "safari";
}

// Không mời ở quản trị, TV, đăng nhập / đăng ký / mật khẩu và bước thanh toán
const NO_INSTALL = ["/admin", "/tv", "/dang-nhap", "/dang-ky", "/quen-mat-khau", "/doi-mat-khau", "/thanh-toan", "/hoi-vien/thanh-toan"];

export const isInstallPath = (pathname: string) => !NO_INSTALL.some((p) => pathname === p || pathname.startsWith(`${p}/`));

/** Bấm ✕, từ chối hộp cài, hoặc xem xong hướng dẫn. */
export const SNOOZE_MS = 14 * 24 * 60 * 60 * 1000;
/** Mốc "ẩn tới khi" dành cho máy đã cài. */
export const INSTALLED = Number.MAX_SAFE_INTEGER;

type BarState = { target: InstallTarget | null; standalone: boolean; pathname: string; hiddenUntil: number; now: number };

export const showInstallBar = ({ target, standalone, pathname, hiddenUntil, now }: BarState) =>
  target !== null && !standalone && now >= hiddenUntil && isInstallPath(pathname);
