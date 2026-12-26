"use client";

import { useEffect, useRef } from "react";
import { TvRecordPanel } from "@/components/member-area/record-card";
import { RecordPlayer } from "@/components/records/record-player";
import { CloseIcon } from "@/components/ui/icons";
import type { Clip } from "@/lib/ranking-card";
import { clipExpired } from "@/lib/tv";

// Popup video trên TV (TV-19, TV-20, XH-2): to gần kín màn, tự phát (tắt tiếng), luôn có cột thông tin – TV ngang bên phải,
// TV dọc dưới video. Đóng bằng ✕, Esc / Back (yêu cầu đóng của <dialog> gốc) hoặc tự đóng khi không ai bấm và video không
// còn chạy. `close()` của <dialog> trả tiêu điểm về đúng dòng vừa bấm.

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

  const panel = <TvRecordPanel item={clip.item} label={clip.label} delta={null} />;

  return (
    <dialog ref={ref} onClose={onClose} aria-label={`Video: ${clip.name}`} className="m-auto h-[94svh] max-h-none w-[96vw] max-w-none flex-col overflow-hidden rounded-2xl border border-cta/60 bg-[#06180f] p-0 text-surface backdrop:bg-black/70 open:flex landscape:flex-row">
      {/* Đứng đầu trong trang để mở popup là tiêu điểm ở ✕; nổi ở góc trên phải (cột TV chừa sẵn chỗ) */}
      <button type="button" onClick={() => ref.current?.close()} aria-label="Đóng" className="absolute top-3 right-3 z-10 grid size-11 cursor-pointer place-items-center rounded-full bg-black/45 text-surface hover:bg-black/65 focus-ring-inverse">
        <CloseIcon />
      </button>
      {/* Khung video 16:9 to nhất còn vừa cả bề ngang lẫn bề cao của phần dành cho nó */}
      <div className="grid min-h-0 min-w-0 flex-1 place-items-center p-3 [container-type:size] portrait:aspect-video portrait:w-full portrait:flex-none">
        <RecordPlayer video={clip.video} speed={clip.speed} name={clip.name} rank={clip.rank} kiosk panel={panel} className="w-[min(100cqw,177.77cqh)]!" />
      </div>
      <div className="relative min-h-0 overflow-hidden border-cta portrait:flex-1 portrait:border-t-4 landscape:w-[clamp(20rem,28vw,34rem)] landscape:shrink-0 landscape:border-l-4">{panel}</div>
    </dialog>
  );
}
