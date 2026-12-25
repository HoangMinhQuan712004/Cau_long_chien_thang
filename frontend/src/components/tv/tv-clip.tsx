"use client";

import { useEffect, useRef } from "react";
import type { Clip } from "@/components/member-area/ranking-parts";
import { RecordPlayer } from "@/components/records/record-player";
import { CloseIcon } from "@/components/ui/icons";
import { formatDayMonthYear, vnDate } from "@/lib/format";
import { clipExpired } from "@/lib/tv";

// Popup video trên TV (TV-19, TV-20): to gần kín màn, tự phát (tắt tiếng). Đóng bằng ✕, Esc / Back (yêu cầu đóng của <dialog>
// gốc) hoặc tự đóng khi không ai bấm và video không còn chạy. `close()` của <dialog> trả tiêu điểm về đúng dòng vừa bấm.

export function TvClip({ clip, onClose }: { clip: Clip; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.showModal();
    let active = Date.now();
    const touch = () => {
      active = Date.now();
    };
    // Nghe ở pha capture: sự kiện của thẻ video không nổi bọt
    const events = ["timeupdate", "pointerdown", "keydown"];
    for (const name of events) el.addEventListener(name, touch, true);
    const timer = window.setInterval(() => {
      if (clipExpired(clip.video.kind, Date.now() - active)) el.close();
    }, 1000);
    return () => {
      window.clearInterval(timer);
      for (const name of events) el.removeEventListener(name, touch, true);
    };
  }, [clip]);

  return (
    <dialog ref={ref} onClose={onClose} aria-label={`Video: ${clip.name}`} className="m-auto h-[94svh] max-h-none w-[96vw] max-w-none flex-col overflow-hidden rounded-2xl border border-cta/60 bg-[#06180f] p-0 text-surface backdrop:bg-black/70 open:flex">
      <div className="flex shrink-0 items-center gap-4 px-5 py-3">
        {/* Tên dài chỉ rút phần tên: tốc độ và ngày luôn hiện đủ (màn dọc: xuống hàng riêng) */}
        <p className="flex min-w-0 flex-1 items-baseline gap-x-3 text-2xl font-extrabold portrait:flex-col portrait:items-start">
          <span className="max-w-full min-w-0 truncate">{clip.name}</span>
          <span className="shrink-0 text-lg font-semibold text-surface/80 tabular-nums">
            {clip.speed} km/h{clip.measuredAt ? ` · đạt ${formatDayMonthYear(vnDate(clip.measuredAt))}` : ""}
          </span>
        </p>
        <button type="button" onClick={() => ref.current?.close()} aria-label="Đóng" className="grid size-11 shrink-0 cursor-pointer place-items-center rounded-full bg-surface/15 hover:bg-surface/25 focus-ring-inverse">
          <CloseIcon />
        </button>
      </div>
      {/* Khung video 16:9 to nhất còn vừa cả bề ngang lẫn bề cao của phần còn lại */}
      <div className="grid min-h-0 flex-1 place-items-center p-3 [container-type:size]">
        <RecordPlayer video={clip.video} speed={clip.speed} name={clip.name} autoPlay className="w-[min(100cqw,177.77cqh)]!" />
      </div>
    </dialog>
  );
}
