"use client";

import { usePathname } from "next/navigation";
import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { CloseIcon } from "@/components/ui/icons";
import { openInstall, snoozeInstall, useInstallBar, useInstallTarget } from "@/lib/install-store";
import { APP_SHORT_NAME } from "@/lib/site";
import { InstallGuideSheet } from "./install-guide";

/**
 * Thanh mời cài app ở đáy màn điện thoại / máy tính bảng (trang khách và khu hội viên), kèm bảng hướng dẫn.
 * Nổi (fixed) nên không đẩy bố cục; nhường các thanh đáy khác và chừa cuối trang: xem globals.css.
 */
export function InstallPrompt() {
  const show = useInstallBar(usePathname());
  return (
    <>
      {show ? (
        <aside
          data-install-bar
          aria-label="Tải app"
          className="fixed inset-x-3 bottom-[max(0.75rem,env(safe-area-inset-bottom))] z-40 mx-auto flex max-w-md items-center gap-3 rounded-2xl border border-border bg-surface py-2 pr-2 pl-3 text-foreground shadow-lg max-lg:[body:has([data-member-nav])_&]:bottom-[calc(5.5rem+env(safe-area-inset-bottom))]"
        >
          {/* eslint-disable-next-line @next/next/no-img-element -- icon app do chính web vẽ */}
          <img src="/pwa-icon/192" alt="" width={40} height={40} className="size-10 shrink-0 rounded-xl" />
          <p className="min-w-0 flex-1 leading-tight">
            <span className="block truncate text-sm font-bold">Tải app {APP_SHORT_NAME}</span>
            <span className="block truncate text-xs text-muted">Mở từ màn hình chính</span>
          </p>
          <Button variant="cta" onClick={() => void openInstall()} className="h-10 shrink-0 px-4">
            Tải về
          </Button>
          <IconButton icon={<CloseIcon />} label="Đóng lời mời cài app trong 14 ngày" tooltip="Đóng" onClick={snoozeInstall} />
        </aside>
      ) : null}
      <InstallGuideSheet />
    </>
  );
}

/** Mục "Tải app" trong menu, luôn mở lại được; chỉ có trên điện thoại / máy tính bảng chưa mở từ app. */
export function InstallEntry({ onClick, children, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  const target = useInstallTarget();
  if (!target) return null;
  return (
    <button
      type="button"
      onClick={(e) => {
        onClick?.(e);
        void openInstall();
      }}
      {...props}
    >
      {children}
    </button>
  );
}
