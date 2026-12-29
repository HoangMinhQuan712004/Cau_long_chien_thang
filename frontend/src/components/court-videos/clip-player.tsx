"use client";

import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/cn";
import type { CourtVideo } from "./requests";
import { clockAt, spotAt, startOf, totalOf } from "./timeline";

// Phát nhiều clip một phút liền mạch như một video dài (không ghép file): hai thẻ <video> thay phiên, thẻ đang ẩn tải sẵn
// clip kế tiếp nên lúc chuyển không phải chờ. Thanh thời gian là của cả danh sách, đồng hồ hiện giờ thật ở sân.
// Clip lỗi (máy đo vừa xóa vì cũ) thì tự sang clip sau; nhiều clip lỗi liền nhau thì dừng và báo.

const Icon = ({ d }: { d: string }) => (
  <svg viewBox="0 0 24 24" className="size-5" fill="currentColor" aria-hidden>
    <path d={d} />
  </svg>
);
const PLAY = "M8 5.5v13l11-6.5z";
const PAUSE = "M7 5h4v14H7zM13 5h4v14h-4z";
const FULL = "M4 9V4h5v2H6v3zm11-5h5v5h-2V6h-3zM6 15v3h3v2H4v-5zm12 0h2v5h-5v-2h3z";
const ctrl = "grid size-11 shrink-0 place-items-center rounded-full text-surface hover:bg-surface/15 focus-ring-inverse sm:size-9";
const RATES = [1, 2, 0.5, 0.25];
const MAX_BROKEN = 3;

type Sides = React.RefObject<(HTMLVideoElement | null)[]>;

function applyRate(sides: Sides, rate: number) {
  for (const v of sides.current) if (v) v.playbackRate = rate;
}

type Props = {
  clips: readonly CourtVideo[];
  index: number;
  onIndex: (index: number) => void;
  /** Tên cho trình đọc màn hình, vd "Sân 4, 18:30–19:00". */
  title: string;
  /** Nhãn góc trên trái (vd "182 km/h"). */
  badge?: React.ReactNode;
  /** Phát ngay khi dựng (người dùng vừa bấm một clip). */
  autoPlay?: boolean;
};

export function ClipPlayer({ clips, index, onIndex, title, badge, autoPlay = false }: Props) {
  const wrap = useRef<HTMLDivElement>(null);
  const videos = useRef<(HTMLVideoElement | null)[]>([null, null]);
  const wantPlay = useRef(autoPlay);
  const pendingOffset = useRef(0);
  const broken = useRef(0);
  const [playing, setPlaying] = useState(false);
  const [offset, setOffset] = useState(0);
  const [drag, setDrag] = useState<number | null>(null);
  const [rate, setRate] = useState(1);
  const [failed, setFailed] = useState(false);
  const [expanded, setExpanded] = useState(false);

  const clip = clips[index];
  const total = totalOf(clips);
  const now = startOf(clips, index) + Math.min(offset, clip.duration_s);
  const shown = drag === null ? { index, offset } : spotAt(clips, drag);

  // Đổi clip: dừng thẻ cũ, đưa thẻ mới tới đúng chỗ rồi phát tiếp nếu đang phát
  useEffect(() => {
    const active = videos.current[index % 2];
    videos.current[(index + 1) % 2]?.pause();
    if (!active) return;
    if (active.error) active.load(); // tải trước bị lỗi: thử lại một lần, còn lỗi thì onError xử lý
    if (active.readyState >= 1) active.currentTime = pendingOffset.current;
    if (wantPlay.current) void active.play().catch(() => undefined);
     
  }, [index]);

  useEffect(() => {
    applyRate(videos, rate);
  }, [rate]);

  useEffect(() => {
    if (!expanded) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setExpanded(false);
    };
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = overflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [expanded]);

  const goTo = (next: number, at: number) => {
    pendingOffset.current = at;
    setOffset(at);
    if (next !== index) onIndex(next);
    else {
      const v = videos.current[index % 2];
      if (v && v.readyState >= 1) v.currentTime = at;
    }
  };
  const seek = (seconds: number) => {
    const to = spotAt(clips, Math.min(Math.max(0, seconds), total));
    goTo(to.index, to.offset);
  };
  const toggle = () => {
    const v = videos.current[index % 2];
    if (!v) return;
    if (!v.paused) {
      wantPlay.current = false;
      v.pause();
      return;
    }
    wantPlay.current = true;
    if (v.ended && index === clips.length - 1) {
      seek(0); // xem hết: phát lại từ đầu
      if (index > 0) return; // đổi clip: effect phát
    }
    void v.play().catch(() => undefined);
  };
  const next = () => {
    if (index < clips.length - 1) goTo(index + 1, 0);
    else {
      wantPlay.current = false;
      setPlaying(false);
    }
  };
  const onLoaded = (v: HTMLVideoElement) => {
    v.playbackRate = rate;
    if (v !== videos.current[index % 2]) return;
    if (pendingOffset.current > 0) v.currentTime = pendingOffset.current;
    if (wantPlay.current) void v.play().catch(() => undefined);
  };
  const onError = () => {
    broken.current += 1;
    if (broken.current >= MAX_BROKEN || index >= clips.length - 1) setFailed(true);
    else goTo(index + 1, 0);
  };
  const retry = () => {
    broken.current = 0;
    wantPlay.current = true;
    setFailed(false);
  };
  const fullscreen = () => {
    if (expanded) return setExpanded(false);
    if (document.fullscreenElement) return void document.exitFullscreen();
    const el = wrap.current;
    // iPhone không có Element Fullscreen API: phủ kín ngay trong trang
    if (el?.requestFullscreen) void el.requestFullscreen().catch(() => setExpanded(true));
    else setExpanded(true);
  };
  const commit = () => {
    if (drag === null) return;
    seek(drag);
    setDrag(null);
  };

  return (
    <div
      ref={wrap}
      role="group"
      aria-label={`Trình phát: ${title}`}
      className={cn("overflow-hidden bg-black", expanded ? "fixed inset-0 z-[100]" : "relative aspect-video w-full rounded-2xl ring-2 ring-cta fullscreen:rounded-none fullscreen:ring-0")}
    >
      {failed ? (
        <div role="alert" className="flex size-full flex-col items-center justify-center gap-3 p-4 text-center text-sm text-surface/80">
          <p>Không phát được video. Clip có thể đã bị xóa vì quá cũ.</p>
          <button type="button" onClick={retry} className="h-11 rounded-full bg-cta px-5 font-semibold text-cta-fg focus-ring-inverse">
            Thử lại
          </button>
        </div>
      ) : (
        [0, 1].map((side) => {
          const isActive = index % 2 === side;
          const own = clips[isActive ? index : index + 1];
          return (
            <video
              key={side}
              ref={(el) => {
                videos.current[side] = el;
              }}
              src={own?.url}
              preload={isActive || playing ? "auto" : "none"}
              muted
              playsInline
              aria-label={isActive ? title : undefined}
              aria-hidden={isActive ? undefined : true}
              onClick={toggle}
              onLoadedMetadata={(e) => onLoaded(e.currentTarget)}
              onPlaying={() => {
                if (!isActive) return;
                broken.current = 0;
                setPlaying(true);
              }}
              onPause={(e) => {
                // Hết clip cũng bắn pause: đang phát nối tiếp thì giữ nguyên nút
                if (isActive && !e.currentTarget.ended) setPlaying(false);
              }}
              onTimeUpdate={(e) => {
                if (isActive) setOffset(e.currentTarget.currentTime);
              }}
              onEnded={() => {
                if (isActive) next();
              }}
              onError={() => {
                if (isActive && own) onError();
              }}
              className={cn("absolute inset-0 size-full object-contain", !isActive && "invisible")}
            />
          );
        })
      )}
      {failed ? null : (
        <>
          {badge ? <div className="pointer-events-none absolute top-3 left-3 rounded-full bg-black/60 px-3 py-1 text-sm font-bold text-surface tabular-nums sm:top-4 sm:left-4">{badge}</div> : null}
          {playing ? null : (
            <button type="button" onClick={toggle} aria-label={`Phát video: ${title}`} className="absolute inset-0 m-auto grid size-16 place-items-center rounded-full bg-cta text-cta-fg shadow-card focus-ring-inverse">
              <Icon d={PLAY} />
            </button>
          )}
          <div className="absolute inset-x-0 bottom-0 flex items-center gap-1 bg-gradient-to-t from-black/80 to-transparent px-2 pt-6 pb-1.5 sm:gap-2 sm:px-3">
            <button type="button" onClick={toggle} aria-label={playing ? "Dừng" : "Phát"} className={ctrl}>
              <Icon d={playing ? PAUSE : PLAY} />
            </button>
            <input
              type="range"
              aria-label="Tua video"
              aria-valuetext={clockAt(clips[shown.index], shown.offset)}
              min={0}
              max={total}
              step={0.1}
              value={drag ?? now}
              onChange={(e) => setDrag(Number(e.target.value))}
              onPointerUp={commit}
              onKeyUp={commit}
              onBlur={commit}
              className="h-11 min-w-0 flex-1 accent-cta sm:h-9"
            />
            <span className="shrink-0 text-xs text-surface tabular-nums">{clockAt(clips[shown.index], shown.offset)}</span>
            <button
              type="button"
              onClick={() => setRate(RATES[(RATES.indexOf(rate) + 1) % RATES.length])}
              aria-label={`Tốc độ phát ${rate}x, bấm để đổi`}
              className={cn("h-11 min-w-12 shrink-0 rounded-full border px-2 text-xs font-semibold tabular-nums focus-ring-inverse sm:h-8", rate !== 1 ? "border-cta bg-cta text-cta-fg" : "border-surface/50 text-surface hover:bg-surface/15")}
            >
              {rate}x
            </button>
            <button type="button" onClick={fullscreen} aria-label="Toàn màn hình" className={ctrl}>
              <Icon d={FULL} />
            </button>
          </div>
        </>
      )}
    </div>
  );
}
