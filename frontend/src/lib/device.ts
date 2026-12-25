// Nhận diện máy, dùng chung cho thông báo đẩy (lib/push.ts) và lời mời cài app (lib/install.ts).

/** iPhone / iPad. iPadOS 13+ báo là "Macintosh" nhưng có cảm ứng. */
export const isIOSDevice = (ua: string, maxTouchPoints: number) => /iPad|iPhone|iPod/.test(ua) || (/Macintosh/.test(ua) && maxTouchPoints > 1);

/** Đang mở từ biểu tượng ngoài màn hình chính (chỉ gọi ở trình duyệt). */
export const isStandaloneApp = () =>
  window.matchMedia("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;
