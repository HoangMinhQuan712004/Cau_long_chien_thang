"use client";

import Link from "next/link";
import { useSyncExternalStore } from "react";
import { CloseIcon, InfoIcon } from "@/components/ui/icons";
import { IconButton } from "@/components/ui/icon-button";
import { useFromHtml } from "@/hooks/use-from-html";

// Dải nhắc hội viên chưa có email nhận mã quên mật khẩu. Tắt thì máy này thôi nhắc 30 ngày.

const KEY = "wk-recovery-hint-off";
const EVENT = "wk-recovery-hint";
const HIDE_MS = 30 * 24 * 60 * 60 * 1000;

// Trình duyệt chặn bộ nhớ ⇒ chỉ nhớ tới khi tải lại trang
let hiddenUntil = 0;

function isHidden(): boolean {
  let until = hiddenUntil;
  try {
    until = Math.max(until, Number(localStorage.getItem(KEY)) || 0);
  } catch {
    // giữ giá trị trong bộ nhớ
  }
  return until > Date.now();
}

function hide() {
  hiddenUntil = Date.now() + HIDE_MS;
  try {
    localStorage.setItem(KEY, String(hiddenUntil));
  } catch {
    // không lưu được thì lần tải sau nhắc lại
  }
  window.dispatchEvent(new Event(EVENT));
}

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(EVENT, onChange);
  };
}

/** Server không biết máy này đã tắt hay chưa nên luôn dựng dải; script chạy ngay khi trình duyệt đọc tới, ẩn dải trước
 *  lần vẽ đầu ⇒ hiện hay ẩn đều không nhảy bố cục. */
const HIDE_SCRIPT = `(function(){try{
if(+localStorage.getItem("${KEY}")>Date.now())document.currentScript.parentElement.hidden=true
}catch(e){}})()`;

type Props = { href: string; onClick: (e: React.MouseEvent) => void };

export function RecoveryReminder({ href, onClick }: Props) {
  const fromHtml = useFromHtml();
  const hidden = useSyncExternalStore(subscribe, isHidden, () => false);
  if (hidden) return null;
  return (
    // suppressHydrationWarning: script có thể đã đặt `hidden`
    <aside aria-label="Nhắc thêm email" className="border-b border-border bg-primary-softer" suppressHydrationWarning>
      {fromHtml ? <script dangerouslySetInnerHTML={{ __html: HIDE_SCRIPT }} /> : null}
      <div className="mx-auto flex max-w-6xl items-center gap-2 px-4 py-1.5">
        <InfoIcon className="shrink-0 text-primary" />
        <Link
          href={href}
          onClick={onClick}
          className="flex min-h-11 min-w-0 flex-1 items-center rounded-sm text-sm font-medium underline underline-offset-2 focus-ring hover:text-primary"
        >
          Thêm và xác minh email để lấy lại mật khẩu khi quên
        </Link>
        <IconButton icon={<CloseIcon />} label="Tắt nhắc thêm email trong 30 ngày" tooltip="Tắt trong 30 ngày" onClick={hide} />
      </div>
    </aside>
  );
}
