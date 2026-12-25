"use client";

import { type ReactNode, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/cn";
import { clipTag } from "@/lib/ranking-card";
import { type RecordVideo, videoYoutubeId, youtubeEmbed, youtubeThumb } from "@/lib/video";

// Trình phát của màn Video & kỷ lục (T-048 AC3). Khung viền vàng, nhãn "Kỷ lục · n km/h", tên + km/h.
// - mp4 / webm: điều khiển riêng (phát/dừng, tua, thời gian, chậm 0.25x, toàn màn hình), preload="metadata", không tự phát.
// - YouTube: ảnh xem trước, bấm ▶ mới nạp iframe youtube-nocookie (dùng điều khiển của YouTube, không có nút 0.25x).
// - Không có video: khung "Chưa có video".
// Nơi gọi đặt `key` theo dòng đang chọn: đổi dòng thì trình phát cũ gỡ ra và dừng.
// Toàn màn hình (mp4 / webm): chỉ khung này được phóng to nên nhãn / thẻ bên ngoài mất ⇒
// - có `panel` (thẻ kỷ lục đầy đủ): chia đôi màn hình, video ~70% bên trái (giữ nguyên khung hình, không cắt), thông tin kín
//   chiều cao bên phải (điện thoại dọc: video giữ khung 16:9 trên, thông tin dưới) (người dùng 14/12);
//   nút "Ẩn thông tin" trả lại video kín màn hình. Mọi bề rộng màn đều hiện thông tin khi vào toàn màn hình (điện thoại 21/12);
// - không có: nhãn km/h + tên ở góc trên trái, có nút ẩn / hiện.
// Trình duyệt không có Element Fullscreen API (iPhone Safari): phóng to ngay trong trang bằng lớp Popover API (top layer,
// phần tử không rời DOM nên video không nạp lại), vẫn là thẻ video playsInline cạnh cột thông tin — KHÔNG gọi
// video.webkitEnterFullscreen (trình phát gốc của iOS toàn màn hình, không chèn được điều khiển riêng / thông tin).

const Icon = ({ d, className = "size-5" }: { d: string; className?: string }) => (
  <svg viewBox="0 0 24 24" className={className} fill="currentColor" aria-hidden>
    <path d={d} />
  </svg>
);
const PLAY = "M8 5.5v13l11-6.5z";
const PAUSE = "M7 5h4v14H7zM13 5h4v14h-4z";
const FULL = "M4 4h6v2H6v4H4zM14 4h6v6h-2V6h-4zM4 14h2v4h4v2H4zM18 14h2v6h-6v-2h4z";

const clock = (sec: number) => {
  const s = Number.isFinite(sec) && sec > 0 ? Math.floor(sec) : 0;
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

const ctrl = "grid size-11 shrink-0 place-items-center rounded-full text-surface hover:bg-surface/15 focus-ring-inverse sm:size-9";

export function RecordPlayer({ video, speed, name, rank, panel, className, kiosk = false }: { video: RecordVideo | null; speed: number; name: string; /** Cú mở từ Bảng xếp hạng: nhãn ghi "Hạng n" thay "Kỷ lục" */ rank?: number; panel?: ReactNode; className?: string; /** Popup trên TV: phát ngay, tắt tiếng; cột thông tin khi toàn màn hình không ẩn được */ kiosk?: boolean }) {
  const title = `${speed} km/h · ${name}`;
  const ytId = video && video.kind === "youtube" ? videoYoutubeId(video) : null;
  const [ytPlaying, setYtPlaying] = useState(kiosk);
  const hideOverlay = ytPlaying && ytId !== null; // iframe đang chạy: nhường chỗ cho điều khiển của YouTube

  return (
    <div className={cn("relative aspect-video w-full overflow-hidden rounded-2xl bg-black shadow-card ring-2 ring-cta/80", className)}>
      {/* Hình sân mờ làm nền khi chưa có hình ảnh từ video */}
      <svg aria-hidden viewBox="0 0 320 180" preserveAspectRatio="none" className="absolute inset-0 size-full text-surface opacity-10" fill="none" stroke="currentColor" strokeWidth="1.5">
        <path d="M60 30h200l40 130H20zM90 70h140M50 110h220M160 30v130" />
      </svg>
      <span aria-hidden className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,color-mix(in_srgb,var(--primary)_30%,transparent),transparent_70%)]" />

      {!video ? (
        <div className="absolute inset-0 grid place-items-center text-center text-sm text-surface/80">
          <p>
            <svg viewBox="0 0 48 48" className="mx-auto mb-2 size-10 text-surface/60" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
              <rect x="5" y="12" width="28" height="24" rx="4" />
              <path d="m33 21 10-6v18l-10-6M6 6l36 36" />
            </svg>
            Chưa có video
          </p>
        </div>
      ) : video.kind === "file" ? (
        <FilePlayer url={video.url} title={title} panel={panel} badge={<SpeedBadge speed={speed} name={name} rank={rank} />} ranked={rank !== undefined} kiosk={kiosk} />
      ) : ytId ? (
        ytPlaying ? (
          <iframe
            src={kiosk ? `${youtubeEmbed(ytId)}&mute=1` : youtubeEmbed(ytId)}
            title={title}
            allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
            allowFullScreen
            referrerPolicy="strict-origin-when-cross-origin"
            className="absolute inset-0 size-full border-0"
          />
        ) : (
          <button type="button" onClick={() => setYtPlaying(true)} aria-label={`Phát video: ${title}`} className="group absolute inset-0 grid size-full place-items-center focus-ring-inverse">
            {/* eslint-disable-next-line @next/next/no-img-element -- ảnh xem trước của YouTube, không qua tối ưu ảnh của Next */}
            <img src={video.thumbnail_url?.startsWith("https://i.ytimg.com/") ? video.thumbnail_url : youtubeThumb(ytId)} alt="" referrerPolicy="no-referrer" className="absolute inset-0 size-full object-cover" />
            <span className="absolute inset-0 bg-black/35 group-hover:bg-black/20" aria-hidden />
            <span className="relative grid size-16 place-items-center rounded-full bg-cta text-cta-fg shadow-card">
              <Icon d={PLAY} className="size-8 translate-x-px" />
            </span>
          </button>
        )
      ) : (
        <div className="absolute inset-0 grid place-items-center p-4 text-center text-sm text-surface/80">
          <a href={video.url} target="_blank" rel="noopener noreferrer" className="underline focus-ring-inverse">
            Mở video
          </a>
        </div>
      )}

      {hideOverlay ? null : (
        <>
          <span className="pointer-events-none absolute top-3 left-3 inline-flex items-center gap-1.5 rounded-full border border-cta bg-black/55 px-3 py-1 text-xs font-bold tracking-wide text-cta uppercase">
            <svg viewBox="0 0 24 24" className="size-3.5" fill="currentColor" aria-hidden>
              <path d="M7 4h10v3a5 5 0 0 1-4 4.9V15h3v2H8v-2h3v-3.1A5 5 0 0 1 7 7zM4 5h2v3a3 3 0 0 1-2-2zm16 0v1a3 3 0 0 1-2 2V5zM8 19h8v2H8z" />
            </svg>
            {clipTag(rank)} · {speed} km/h
          </span>
          <p className={cn("pointer-events-none absolute left-3 max-w-[calc(100%-1.5rem)] truncate text-sm font-semibold text-surface drop-shadow", video?.kind === "file" ? "bottom-14" : "bottom-3")}>
            {name} · <span className="text-cta tabular-nums">{speed} km/h</span>
          </p>
        </>
      )}
      {/* Bốn góc khung ngắm */}
      {(["top-2 left-2 border-t-2 border-l-2", "top-2 right-2 border-t-2 border-r-2", "bottom-2 left-2 border-b-2 border-l-2", "bottom-2 right-2 border-b-2 border-r-2"] as const).map((c) => (
        <span key={c} aria-hidden className={cn("pointer-events-none absolute size-5 rounded-sm border-cta", c)} />
      ))}
    </div>
  );
}

/** Nhãn mặc định ở góc khi toàn màn hình (nơi gọi không có thẻ kỷ lục). */
function SpeedBadge({ speed, name, rank }: { speed: number; name: string; rank?: number }) {
  return (
    <div className="rounded-2xl bg-black/60 px-4 py-2 text-surface backdrop-blur">
      <p className="text-xs font-bold tracking-widest text-cta uppercase">{clipTag(rank)}</p>
      <p className="text-3xl font-extrabold tabular-nums">
        {speed}
        <span className="ml-1 text-base font-bold">km/h</span>
      </p>
      <p className="max-w-64 truncate text-sm text-surface/85">{name}</p>
    </div>
  );
}

type Overlay = "" | "popover" | "fixed";

function FilePlayer({ url, title, panel, badge, ranked, kiosk }: { url: string; title: string; panel?: ReactNode; badge: ReactNode; ranked: boolean; kiosk: boolean }) {
  const wrap = useRef<HTMLDivElement>(null);
  const vid = useRef<HTMLVideoElement>(null);
  const fullBtn = useRef<HTMLButtonElement>(null);
  const [playing, setPlaying] = useState(false);
  const [now, setNow] = useState(0);
  const [total, setTotal] = useState(0);
  const [slow, setSlow] = useState(false);
  const [failed, setFailed] = useState(false);
  // Bấm "Thử lại" ⇒ đổi key để dựng lại thẻ video, nạp lại từ đầu
  const [attempt, setAttempt] = useState(0);
  // Đang toàn màn hình (Element Fullscreen API trên chính khung này) ⇒ hiện thông tin; người xem có thể ẩn đi
  const [nativeFull, setNativeFull] = useState(false);
  // Không có Element Fullscreen API (iPhone Safari): phóng to trong trang — "popover" = lớp Popover API (top layer);
  // "fixed" = đường dự phòng cho trình duyệt không có Popover API (iOS ≤16.7…), đưa ra document.body (hoặc <dialog> đang mở
  // nếu trình phát nằm trong Modal) bằng portal để thanh đầu trang / thanh dưới không đè lên lớp phủ.
  const [overlay, setOverlay] = useState<Overlay>("");
  const [portalEl, setPortalEl] = useState<HTMLElement | null>(null);
  // Chỗ đang phát của thẻ video trước khi nó bị dựng lại (đổi giữa trong hộp và portal): trả lại sau khi dựng
  const resume = useRef<{ time: number; playing: boolean } | null>(null);
  const full = nativeFull || overlay !== "";
  const [showInfo, setShowInfo] = useState(true);
  const split = full && !failed && panel != null && showInfo;

  const snapshot = useCallback(() => {
    const v = vid.current;
    resume.current = v ? { time: v.currentTime, playing: !v.paused } : null;
  }, []);

  const exitOverlay = useCallback(() => {
    if (overlay === "fixed") snapshot(); // portal gỡ ra, thẻ video gắn lại trong hộp ⇒ dựng lại
    setOverlay("");
  }, [overlay, snapshot]);

  // Đường dự phòng "fixed": chọn nơi vẽ lớp phủ — trong <dialog> đang mở (Modal, top layer) thì vẽ vào chính dialog đó,
  // còn lại ra document.body để thoát khỏi stacking context của PageBanner (isolate) — không bị thanh đầu/dưới che
  const openFixed = useCallback(() => {
    const el = wrap.current;
    setPortalEl((el?.closest("dialog") as HTMLElement | null) ?? document.body);
    setOverlay("fixed");
  }, []);

  const toFixed = useCallback(() => {
    if (overlay === "popover") snapshot(); // popover không rời DOM, portal thì có ⇒ giữ chỗ đang phát
    openFixed();
  }, [overlay, snapshot, openFixed]);

  useEffect(() => {
    const onChange = () => {
      const on = document.fullscreenElement !== null && document.fullscreenElement === wrap.current;
      setNativeFull(on);
      if (on) setShowInfo(true); // vào toàn màn hình: hiện cột thông tin trên mọi bề rộng màn (kể cả điện thoại)
    };
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  // Lớp Popover (top layer): mở ngay sau khi gắn thuộc tính popover — phần tử không rời DOM nên video không nạp lại.
  // Màn báo lỗi / "Thử lại" chỉ đổi nội dung bên trong gốc `wrap`; nếu vì lý do nào đó popover chưa mở / bị đóng thì mở lại,
  // mở không được ⇒ chuyển sang đường dự phòng "fixed" (portal) thay vì để phần tử ở display:none.
  useLayoutEffect(() => {
    const el = wrap.current;
    if (!el || overlay !== "popover" || failed) return;
    let open = false;
    try {
      open = el.matches(":popover-open");
    } catch {
      open = false;
    }
    if (open) return;
    try {
      el.showPopover();
    } catch {
      try {
        if (el.matches(":popover-open")) return;
      } catch {
        // không kiểm được trạng thái ⇒ coi như chưa mở
      }
      toFixed();
    }
  }, [overlay, failed, attempt, toFixed]);

  // Đóng lớp popover khi rời chế độ phóng to hoặc gỡ trình phát
  useLayoutEffect(() => {
    if (overlay !== "popover") return;
    const el = wrap.current;
    return () => {
      if (el && typeof el.hidePopover === "function") {
        try {
          el.hidePopover();
        } catch {
          // đã đóng
        }
      }
    };
  }, [overlay]);

  // Đường dự phòng (portal) dựng lại thẻ video: đặt lại đúng chỗ đang phát và phát tiếp nếu trước đó đang phát.
  // `resume` chỉ được chụp ở đường "fixed" (vào/ra portal, hoặc popover hỏng phải chuyển sang portal), nên đường popover
  // không có gì để làm ở đây — không gán currentTime, không gọi play() thêm.
  useEffect(() => {
    const r = resume.current;
    const v = vid.current;
    if (!r || !v) return;
    resume.current = null;
    const apply = () => {
      try {
        v.currentTime = r.time;
      } catch {
        // thời lượng chưa sẵn: bỏ qua
      }
      if (r.playing) void v.play().catch(() => setPlaying(false));
    };
    if (v.readyState >= 1) apply();
    else v.addEventListener("loadedmetadata", apply, { once: true });
    return () => v.removeEventListener("loadedmetadata", apply);
  }, [overlay]);

  // Phóng to trong trang: Esc chỉ thoát phóng to (không để Modal / dialog bên ngoài đóng theo), nền không cuộn
  useEffect(() => {
    if (!overlay) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      exitOverlay();
    };
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      document.body.style.overflow = overflow;
    };
  }, [overlay, exitOverlay]);

  // Mở toàn màn hình / lớp phủ: tiêu điểm vào nút thoát; đóng: trả về nút Toàn màn hình
  const prevFull = useRef(false);
  useEffect(() => {
    const was = prevFull.current;
    prevFull.current = full;
    if (full || was) fullBtn.current?.focus({ preventScroll: true });
  }, [full, failed]);

  // Một số trình duyệt đặt lại tốc độ khi nạp lại / kết thúc: áp lại mỗi lần đổi
  useEffect(() => {
    if (vid.current) vid.current.playbackRate = slow ? 0.25 : 1;
  }, [slow, playing]);

  const toggle = () => {
    const v = vid.current;
    if (!v) return;
    if (v.paused) void v.play().catch(() => setPlaying(false));
    else v.pause();
  };

  // iPhone Safari không có Element Fullscreen API: phóng to ngay trong trang, vẫn là thẻ video playsInline
  // (không gọi video.webkitEnterFullscreen — trình phát gốc của iOS, không có chỗ cho điều khiển riêng / cột thông tin)
  // Đường "popover" không rời DOM nên không đụng tới thẻ video đang phát; chỉ đường "fixed" (portal, dựng lại thẻ video)
  // mới chụp chỗ đang phát để trả lại sau khi dựng.
  const enterOverlay = () => {
    setShowInfo(true);
    if (typeof HTMLElement !== "undefined" && "showPopover" in HTMLElement.prototype) setOverlay("popover");
    else {
      snapshot();
      openFixed();
    }
  };

  const fullscreen = () => {
    if (overlay) {
      exitOverlay();
      return;
    }
    if (document.fullscreenElement) {
      void document.exitFullscreen();
      return;
    }
    const el = wrap.current;
    // Máy tính / Android: Element Fullscreen API — khung này phủ kín màn hình; không được thì phóng to trong trang
    if (el && typeof el.requestFullscreen === "function") void el.requestFullscreen().catch(enterOverlay);
    else enterOverlay();
  };

  // Phóng to trong trang: "popover" lên top layer (cần thuộc tính popover="manual" + showPopover);
  // "fixed" cho trình duyệt không có Popover API — vẽ ra ngoài cây trang (portal) để không bị thanh đầu/dưới đè
  const rootClass =
    overlay === "popover"
      ? "fixed inset-0 z-[100] m-0 size-full max-h-none max-w-none overflow-hidden border-0 bg-black p-0"
      : overlay === "fixed"
        ? "fixed inset-0 z-[100] overflow-hidden bg-black"
        : "absolute inset-0 bg-black";

  const root = (
    <div
      ref={wrap}
      popover={overlay === "popover" ? "manual" : undefined}
      role={full ? "dialog" : undefined}
      aria-modal={full ? true : undefined}
      aria-label={full ? `Video toàn màn hình · ${title}` : undefined}
      className={cn(rootClass, split && "flex flex-col landscape:flex-row")}
      // Điện thoại có tai thỏ / thanh cử chỉ: nội dung không lọt vào vùng an toàn khi phóng to trong trang
      style={overlay ? { padding: "env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left)" } : undefined}
    >
      {failed ? (
        // Màn báo lỗi vẽ bên trong gốc `wrap`: giữ nguyên trạng thái phóng to (lớp phủ / popover) và nút thoát
        <div role="alert" className="flex size-full flex-col items-center justify-center gap-3 p-4 text-center text-sm text-surface/80">
          <p>Không phát được video. Vui lòng thử lại.</p>
          <div className="flex flex-wrap items-center justify-center gap-4">
            <button
              type="button"
              onClick={() => {
                setFailed(false);
                setPlaying(false);
                setNow(0);
                setTotal(0);
                setAttempt((a) => a + 1);
              }}
              className="rounded-full bg-cta px-4 py-2 font-medium text-cta-fg focus-ring-inverse"
            >
              Thử lại
            </button>
            <a href={url} target="_blank" rel="noopener noreferrer" className="underline focus-ring-inverse">
              Mở video
            </a>
            {full ? (
              <button ref={fullBtn} type="button" onClick={fullscreen} className="rounded-full border border-surface/60 px-4 py-2 font-medium text-surface hover:bg-surface/15 focus-ring-inverse">
                Thoát toàn màn hình
              </button>
            ) : null}
          </div>
        </div>
      ) : (
        <>
          <div className={cn("relative min-h-0 min-w-0", split ? "flex-1" : "size-full")}>
            <video
              key={attempt}
              ref={vid}
              src={url}
              preload="metadata"
              autoPlay={kiosk}
              muted={kiosk}
              playsInline
              aria-label={title}
              onClick={toggle}
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
              onEnded={() => setPlaying(false)}
              onTimeUpdate={(e) => setNow(e.currentTarget.currentTime)}
              onLoadedMetadata={(e) => {
                setTotal(e.currentTarget.duration);
                e.currentTarget.playbackRate = slow ? 0.25 : 1;
              }}
              onError={() => setFailed(true)}
              className="size-full object-contain"
            />
            {playing ? null : (
              <button type="button" onClick={toggle} aria-label={`Phát video: ${title}`} className="absolute inset-0 m-auto grid size-16 place-items-center rounded-full bg-cta text-cta-fg shadow-card focus-ring-inverse">
                <Icon d={PLAY} className="size-8 translate-x-px" />
              </button>
            )}
            {full && panel == null ? (
              <div className="absolute top-4 left-4 flex flex-col items-start gap-2 sm:top-6 sm:left-6">
                {showInfo ? <div className="pointer-events-none">{badge}</div> : null}
                <button
                  type="button"
                  onClick={() => setShowInfo((v) => !v)}
                  aria-pressed={showInfo}
                  className="rounded-full bg-black/55 px-3 py-1.5 text-xs font-semibold text-surface backdrop-blur hover:bg-black/75 focus-ring-inverse"
                >
                  {showInfo ? "Ẩn thông tin" : "Hiện thông tin"}
                </button>
              </div>
            ) : null}
            {/* Cú trên bảng: ẩn cột rồi vẫn còn nhãn hạng · km/h ở góc trái */}
            {full && panel != null && !showInfo && ranked ? <div className="pointer-events-none absolute top-4 left-4 sm:top-6 sm:left-6">{badge}</div> : null}
            {full && panel != null && !showInfo ? (
              <button
                type="button"
                onClick={() => setShowInfo(true)}
                className="absolute top-4 right-4 inline-flex items-center gap-1.5 rounded-full bg-black/55 px-4 py-2 text-sm font-semibold text-surface backdrop-blur hover:bg-black/75 focus-ring-inverse sm:top-6 sm:right-6"
              >
                <span aria-hidden>‹</span> Hiện thông tin
              </button>
            ) : null}
            <div className="absolute inset-x-0 bottom-0 flex items-center gap-1 bg-gradient-to-t from-black/80 to-transparent px-2 pt-6 pb-1.5 sm:gap-2 sm:px-3">
              <button type="button" onClick={toggle} aria-label={playing ? "Dừng" : "Phát"} className={ctrl}>
                <Icon d={playing ? PAUSE : PLAY} />
              </button>
              <input
                type="range"
                aria-label="Tua video"
                min={0}
                max={total > 0 ? total : 0}
                step={0.1}
                value={Math.min(now, total || 0)}
                disabled={!(total > 0)}
                onChange={(e) => {
                  const t = Number(e.target.value);
                  if (vid.current) vid.current.currentTime = t;
                  setNow(t);
                }}
                className="h-11 min-w-0 flex-1 accent-cta sm:h-9"
              />
              <span className="shrink-0 text-xs text-surface tabular-nums">
                {clock(now)} / {clock(total)}
              </span>
              <button
                type="button"
                aria-pressed={slow}
                onClick={() => setSlow((s) => !s)}
                className={cn("h-11 shrink-0 rounded-full border px-3 text-xs font-semibold focus-ring-inverse sm:h-8", slow ? "border-cta bg-cta text-cta-fg" : "border-surface/50 text-surface hover:bg-surface/15")}
              >
                Chậm 0.25x
              </button>
              <button ref={fullBtn} type="button" onClick={fullscreen} aria-label={full ? "Thoát toàn màn hình" : "Toàn màn hình"} className={ctrl}>
                <Icon d={FULL} />
              </button>
            </div>
          </div>
          {split ? (
            // Cột thông tin: ngang ⇒ bên phải, rộng ~28% (20–34rem); màn dọc rộng ⇒ nửa dưới;
            // điện thoại dựng dọc hẹp ⇒ khung gọn theo nội dung dưới video (video chiếm phần lớn màn hình) — bản gọn ở RecordPanel.
            // Cột TV co theo khung, khung không cao thì cột mất ⇒ TV dọc hẹp cũng cao nửa màn
            <aside className={cn("relative min-h-0 overflow-hidden border-cta h-auto portrait:border-t-4 sm:portrait:h-1/2 landscape:shrink-0 landscape:w-[clamp(20rem,28vw,34rem)] landscape:border-l-4", kiosk && "portrait:h-1/2")}>
              {panel}
              {kiosk ? null : (
                <button
                  type="button"
                  onClick={() => setShowInfo(false)}
                  className="absolute top-4 right-4 inline-flex items-center gap-1.5 rounded-full border border-cta/60 bg-surface/80 px-4 py-2 text-sm font-bold text-accent-fg backdrop-blur hover:bg-surface focus-ring max-sm:portrait:top-2 max-sm:portrait:right-auto max-sm:portrait:left-3 max-sm:portrait:px-3 max-sm:portrait:py-1 max-sm:portrait:text-xs [@media(max-height:31.25rem)_and_(orientation:landscape)]:top-2 [@media(max-height:31.25rem)_and_(orientation:landscape)]:right-2 [@media(max-height:31.25rem)_and_(orientation:landscape)]:px-2.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:py-1 [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-xs"
                >
                  Ẩn thông tin <span aria-hidden>›</span>
                </button>
              )}
            </aside>
          ) : null}
        </>
      )}
    </div>
  );

  return overlay === "fixed" && portalEl ? createPortal(root, portalEl) : root;
}
