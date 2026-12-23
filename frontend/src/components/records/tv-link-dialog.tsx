"use client";

import { useEffect, useId, useState } from "react";
import { authFailure } from "@/components/booking-engine/booking-dialogs";
import { btnCls, btnPrimaryCls, inputCls } from "@/components/booking-engine/ui";
import { Modal } from "@/components/ui/modal";
import { errorText } from "@/lib/api/write";
import { toast } from "@/lib/feedback";
import { getTvLink } from "./requests";

/** Link màn hình TV ở sân (`/tv?ma=…`) cho Admin: chép hoặc mở. Ai có link đều xem được nên nhắc không đăng công khai. */
export function TvLinkDialog({ onClose }: { onClose: () => void }) {
  const id = useId();
  const [link, setLink] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let off = false;
    void getTvLink().then((res) => {
      if (off) return;
      if (res.ok) setLink(window.location.origin + res.data.path);
      else if (!authFailure(res.error)) setError(errorText(res.error));
    });
    return () => {
      off = true;
    };
  }, []);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link);
      toast("Đã chép link màn hình TV.");
    } catch {
      document.getElementById(id)?.focus(); // trình duyệt chặn: ô đã bôi sẵn để tự chép
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      size="medium"
      title="Màn hình TV"
      footer={
        <>
          <button type="button" disabled={!link} onClick={() => void copy()} className={btnCls}>
            Chép link
          </button>
          <a href={link || undefined} aria-disabled={!link} target="_blank" rel="noopener noreferrer" className={btnPrimaryCls}>
            Mở
          </a>
        </>
      }
    >
      <div className="space-y-2">
        <label htmlFor={id} className="text-sm font-semibold">
          Link chiếu video kỷ lục trên tivi
        </label>
        <input id={id} readOnly value={link} placeholder={error ? "" : "Đang tải…"} onFocus={(e) => e.currentTarget.select()} className={inputCls} />
        {error ? (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        ) : (
          <p className="text-sm text-muted">Mở link này trên trình duyệt của tivi, không cần đăng nhập. Ai có link đều xem được nên đừng đăng công khai.</p>
        )}
      </div>
    </Modal>
  );
}
