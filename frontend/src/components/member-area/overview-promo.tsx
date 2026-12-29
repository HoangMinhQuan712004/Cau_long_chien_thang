"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useResetOnHide } from "@/hooks/use-reset-on-hide";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/cn";

// Khung ảnh quảng cáo của Tổng quan: thay khối "Tiếp theo" + Phòng đang trống khi Admin có ảnh đang bật.
// Cuộn bằng scroll-snap của trình duyệt (vuốt sẵn có); hẹn giờ và chấm chỉ việc cuộn tới ảnh cần.

type Banner = components["schemas"]["PublicBanner"];

const INTERVAL_MS = 5000;
/** Di quá ngưỡng này (px) là kéo, không phải bấm; quá SWIPE thì sang ảnh kế. */
const DRAG = 8;
const SWIPE = 40;

const isCalm = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** 1 ảnh: đứng yên. Từ 2 ảnh: tự chuyển mỗi 5 giây, vòng lại; dừng khi rê chuột / chạm / focus bàn phím / tab ẩn. */
export function PromoBanners({ banners }: { banners: Banner[] }) {
  const scroller = useRef<HTMLUListElement>(null);
  const press = useRef<{ x: number; y: number } | null>(null);
  const [scrolled, setScrolled] = useState(0);
  // Ba lý do dừng độc lập: chuột rời đi mà bàn phím còn ở trong khung thì vẫn dừng
  const [isHovered, setIsHovered] = useState(false);
  const [isFocused, setIsFocused] = useState(false);
  const [isTouching, setIsTouching] = useState(false);
  const isPaused = isHovered || isFocused || isTouching;
  // Vừa nhấn phím Tab trong trang này (chưa nhả)
  const isTabbing = useRef(false);
  // Tăng mỗi lần quay lại tab ⇒ đếm lại đủ 5 giây
  const [wake, setWake] = useState(0);
  // Ảnh đầu xong mới tải trước ảnh kế tiếp (không giành mạng lúc mở trang)
  const [isFirstReady, setIsFirstReady] = useState(false);
  const count = banners.length;
  const index = Math.min(scrolled, count - 1);

  function goTo(i: number) {
    const el = scroller.current;
    el?.scrollTo({ left: i * el.clientWidth, behavior: isCalm() ? "auto" : "smooth" });
  }

  useEffect(() => {
    if (count < 2 || isPaused) return;
    const id = setInterval(() => {
      if (document.visibilityState === "visible" && !isCalm()) goTo((index + 1) % count);
    }, INTERVAL_MS);
    return () => clearInterval(id);
  }, [count, index, isPaused, wake]);

  function resume() {
    setIsHovered(false);
    setIsFocused(false);
    setIsTouching(false);
  }

  // Tab ẩn: trình duyệt không báo chuột rời / nhấc tay ⇒ xóa hết lý do dừng, quay lại thì chuột di trên ảnh mới dừng tiếp
  useEffect(() => {
    const onVisibility = () => {
      resume();
      if (document.visibilityState === "visible") setWake((n) => n + 1);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Tab") isTabbing.current = !e.ctrlKey && !e.altKey && !e.metaKey;
    };
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.key === "Tab") isTabbing.current = false;
    };
    const onWindowBlur = () => {
      isTabbing.current = false;
      setIsFocused(false);
    };
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", onWindowBlur);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", onWindowBlur);
    };
  }, []);

  // Next giữ trang ẩn rồi hiện lại: bắt đầu từ ảnh đầu; chuột đang ở trên ảnh lúc bấm link thì không kẹt "dừng"
  useResetOnHide(() => {
    setScrolled(0);
    resume();
  });
  useEffect(() => {
    if (scroller.current) scroller.current.scrollLeft = 0;
  }, []);

  const isDrag = (e: { clientX: number; clientY: number }) =>
    press.current !== null && Math.hypot(e.clientX - press.current.x, e.clientY - press.current.y) > DRAG;

  return (
    <section
      aria-label="Ảnh quảng cáo"
      // Chạm cũng bắn pointerenter nhưng không có lúc "rời" ⇒ chỉ tính chuột
      onPointerEnter={(e) => e.pointerType === "mouse" && setIsHovered(true)}
      onPointerMove={(e) => e.pointerType === "mouse" && setIsHovered(true)}
      onPointerLeave={(e) => e.pointerType === "mouse" && setIsHovered(false)}
      onTouchStart={() => setIsTouching(true)}
      onTouchEnd={(e) => e.touches.length === 0 && setIsTouching(false)}
      onTouchCancel={() => setIsTouching(false)}
      // Dừng theo bàn phím chỉ khi vừa Tab vào khung. Không dựa vào sự kiện focus: bấm ảnh mở tab mới rồi quay lại,
      // trình duyệt trả focus cho link (có cả :focus-visible) và khung sẽ đứng mãi
      onKeyUp={(e) => e.key === "Tab" && isTabbing.current && setIsFocused(true)}
      onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && setIsFocused(false)}
      // Bấm chuột / chạm không để focus lại trên link và chấm ⇒ quay lại tab không còn viền focus bám trên ảnh
      onPointerDown={(e) => {
        setIsFocused(false);
        const focused = document.activeElement;
        if (focused && e.currentTarget.contains(focused)) (focused as HTMLElement).blur();
      }}
      onMouseDown={(e) => e.preventDefault()}
    >
      <ul
        ref={scroller}
        className="flex snap-x snap-mandatory overflow-x-auto overscroll-x-contain rounded-2xl shadow-card scrollbar-none"
        onScroll={(e) => {
          const el = e.currentTarget;
          if (el.clientWidth > 0) setScrolled(Math.round(el.scrollLeft / el.clientWidth));
        }}
        onPointerDown={(e) => {
          press.current = { x: e.clientX, y: e.clientY };
        }}
        // Cảm ứng do trình duyệt tự cuộn; chuột thì kéo quá SWIPE là sang ảnh trước / sau
        onPointerUp={(e) => {
          const dx = press.current ? e.clientX - press.current.x : 0;
          if (e.pointerType === "mouse" && Math.abs(dx) > SWIPE) goTo(Math.max(0, Math.min(count - 1, index - Math.sign(dx))));
        }}
        // Kéo / vuốt rồi thả trên link vẫn sinh click ⇒ bỏ. detail = 0: bấm bằng bàn phím
        onClickCapture={(e) => {
          if (e.detail === 0 || !isDrag(e)) return;
          e.preventDefault();
          e.stopPropagation();
        }}
      >
        {banners.map((b, i) => (
          <PromoSlide
            key={b.image_url}
            banner={b}
            isEager={i === 0 || (isFirstReady && i <= index + 1)}
            onReady={i === 0 ? () => setIsFirstReady(true) : undefined}
          />
        ))}
      </ul>
      {count > 1 ? (
        <div className="mt-1 flex justify-center">
          {banners.map((b, i) => (
            <button
              key={b.id}
              type="button"
              aria-label={`Ảnh ${i + 1} trên ${count}: ${b.description}`}
              aria-current={i === index || undefined}
              onClick={() => goTo(i)}
              className="group grid h-8 w-7 place-items-center rounded-lg focus-ring"
            >
              <span className={cn("size-2 rounded-full transition-colors", i === index ? "bg-primary" : "bg-border-strong group-hover:bg-muted")} />
            </button>
          ))}
        </div>
      ) : null}
    </section>
  );
}

// Viền focus vẽ vào trong: khung cuộn cắt phần ngoài, bóng inset thì bị ảnh che
const LINK = "block size-full focus-visible:outline-3 focus-visible:-outline-offset-3 focus-visible:outline-primary";

/** Một ảnh: khung giữ chỗ 2:1; ảnh lỗi thì hiện mô tả trong khung. */
export function PromoSlide({ banner, isEager, onReady }: { banner: Banner; isEager: boolean; onReady?: () => void }) {
  const [isBroken, setIsBroken] = useState(false);
  const { link, description } = banner;

  const picture = isBroken ? (
    <span className="grid size-full place-items-center p-4 text-center font-semibold text-balance text-primary">{description}</span>
  ) : (
    // eslint-disable-next-line @next/next/no-img-element -- ảnh đã được server cắt 2:1 và thu nhỏ; URL có ?v= theo etag
    <img
      src={banner.image_url}
      alt={description}
      width={1600}
      height={800}
      loading={isEager ? "eager" : "lazy"}
      draggable={false}
      onLoad={onReady}
      onError={() => {
        setIsBroken(true);
        onReady?.();
      }}
      className="size-full object-cover"
    />
  );

  return (
    // relative: chữ sr-only trong ảnh ngoài khung không làm trang tràn ngang
    <li className="relative aspect-2/1 w-full shrink-0 snap-center snap-always overflow-hidden bg-primary-softer">
      {!link ? (
        picture
      ) : link.startsWith("/") ? (
        <Link href={link} draggable={false} className={LINK}>
          {picture}
        </Link>
      ) : (
        <a href={link} target="_blank" rel="noopener noreferrer" draggable={false} className={LINK}>
          {picture}
          <span className="sr-only"> (mở trong tab mới)</span>
        </a>
      )}
    </li>
  );
}
