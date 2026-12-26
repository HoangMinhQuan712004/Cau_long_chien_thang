"use client";

import { useEffect, useId, useRef } from "react";
import { RecordCard, RecordPanel } from "@/components/member-area/record-card";
import { RecordPlayer } from "@/components/records/record-player";
import { IconButton } from "@/components/ui/icon-button";
import { CloseIcon } from "@/components/ui/icons";
import { useBackdropClose } from "@/hooks/use-backdrop-close";
import { formatDayMonthYear, vnDate } from "@/lib/format";
import type { Clip } from "@/lib/ranking-card";

// Popup video mở từ Bảng xếp hạng của hội viên (T-049, XH-1): máy tính có thẻ thông tin bên cạnh video, điện thoại dọc thẻ
// nằm dưới, điện thoại xoay ngang phủ kín màn với cột gọn bên phải (thẻ quá cao cho màn thấp). Toàn màn hình của trình phát
// cũng có cột. <dialog> gốc: bẫy phím Tab, đóng bằng Esc, trả tiêu điểm về nút vừa bấm.

export function RankClip({ clip, onClose }: { clip: Clip; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const close = () => ref.current?.close();
  const backdrop = useBackdropClose(close);

  useEffect(() => {
    const el = ref.current;
    if (el && !el.open) el.showModal();
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={onClose}
      {...backdrop}
      className="m-auto max-h-[calc(100dvh-2rem)] w-[calc(100vw-1.5rem)] max-w-5xl animate-scale-in flex-col overflow-hidden rounded-xl border border-border bg-surface p-0 text-foreground shadow-xl backdrop:animate-fade-in backdrop:bg-black/45 open:flex [@media(max-height:31.25rem)_and_(orientation:landscape)]:h-dvh [@media(max-height:31.25rem)_and_(orientation:landscape)]:max-h-none [@media(max-height:31.25rem)_and_(orientation:landscape)]:w-full [@media(max-height:31.25rem)_and_(orientation:landscape)]:max-w-none [@media(max-height:31.25rem)_and_(orientation:landscape)]:rounded-none [@media(max-height:31.25rem)_and_(orientation:landscape)]:border-0 [@media(max-height:31.25rem)_and_(orientation:landscape)]:bg-black [@media(max-height:31.25rem)_and_(orientation:landscape)]:pr-[env(safe-area-inset-right)] [@media(max-height:31.25rem)_and_(orientation:landscape)]:pb-[env(safe-area-inset-bottom)] [@media(max-height:31.25rem)_and_(orientation:landscape)]:pl-[env(safe-area-inset-left)]"
    >
      {/* Màn thấp kín màn: hộp chừa tai thỏ / thanh cử chỉ (nền đen ở phần chừa); đầu hộp chỉ còn nút đóng, nổi trên góc cột thông tin (tên và tốc độ đã có trong cột) */}
      <div className="flex shrink-0 items-center justify-between gap-4 border-b border-border px-5 py-4 [@media(max-height:31.25rem)_and_(orientation:landscape)]:absolute [@media(max-height:31.25rem)_and_(orientation:landscape)]:top-2 [@media(max-height:31.25rem)_and_(orientation:landscape)]:right-[calc(0.75rem+env(safe-area-inset-right))] [@media(max-height:31.25rem)_and_(orientation:landscape)]:z-10 [@media(max-height:31.25rem)_and_(orientation:landscape)]:border-0 [@media(max-height:31.25rem)_and_(orientation:landscape)]:p-0">
        <div className="min-w-0 [@media(max-height:31.25rem)_and_(orientation:landscape)]:sr-only">
          <h2 id={titleId} className="truncate text-lg font-bold">
            {clip.name}
          </h2>
          <p className="text-ui text-muted">
            {clip.speed} km/h · đạt {formatDayMonthYear(vnDate(clip.measuredAt))}
          </p>
        </div>
        <IconButton icon={<CloseIcon />} label="Đóng" onClick={close} className="-m-1" />
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-4 sm:p-5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:flex [@media(max-height:31.25rem)_and_(orientation:landscape)]:overflow-hidden [@media(max-height:31.25rem)_and_(orientation:landscape)]:p-0">
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)] [@media(max-height:31.25rem)_and_(orientation:landscape)]:w-full [@media(max-height:31.25rem)_and_(orientation:landscape)]:grid-cols-[minmax(0,1fr)_clamp(18rem,34vw,22rem)] [@media(max-height:31.25rem)_and_(orientation:landscape)]:grid-rows-[minmax(0,1fr)] [@media(max-height:31.25rem)_and_(orientation:landscape)]:gap-0">
          <div className="min-w-0 self-center [@media(max-height:31.25rem)_and_(orientation:landscape)]:flex [@media(max-height:31.25rem)_and_(orientation:landscape)]:items-center [@media(max-height:31.25rem)_and_(orientation:landscape)]:self-stretch [@media(max-height:31.25rem)_and_(orientation:landscape)]:bg-black">
            <RecordPlayer video={clip.video} speed={clip.speed} name={clip.name} rank={clip.rank} panel={<RecordPanel item={clip.item} label={clip.label} delta={null} />} />
          </div>
          <div className="min-w-0 [@media(max-height:31.25rem)_and_(orientation:landscape)]:hidden">
            <RecordCard item={clip.item} label={clip.label} delta={null} />
          </div>
          <div className="hidden min-h-0 border-cta [@media(max-height:31.25rem)_and_(orientation:landscape)]:block [@media(max-height:31.25rem)_and_(orientation:landscape)]:border-l-4">
            <RecordPanel item={clip.item} label={clip.label} delta={null} hint="" />
          </div>
        </div>
      </div>
    </dialog>
  );
}
