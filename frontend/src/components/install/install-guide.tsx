"use client";

import { useEffect, useRef, useState } from "react";
import { BottomSheet } from "@/components/ui/bottom-sheet";
import { Button } from "@/components/ui/button";
import { CopyButton } from "@/components/web-booking/pay-parts";
import { cn } from "@/lib/cn";
import type { InstallGuide, InstallTarget } from "@/lib/install";
import { closeGuide, useInstallGuideOpen, useInstallTarget } from "@/lib/install-store";
import { APP_SHORT_NAME } from "@/lib/site";

// Bảng hướng dẫn cài app có hình. Hình tự vẽ theo giao diện web mình, chỉ để khách nhận ra nút cần bấm.
// Chữ theo menu tiếng Việt của máy, kèm tên tiếng Anh cho máy để tiếng Anh.

// Nhận sai trình duyệt thì khách vẫn chọn được cách khác
const TABS: Record<InstallTarget["os"], [InstallGuide, string][]> = {
  ios: [
    ["safari-new", "Safari mới"],
    ["safari", "Safari cũ"],
    ["chrome", "Chrome"],
    ["ipad", "iPad"],
    ["in-app", "Zalo, Facebook…"],
  ],
  android: [
    ["android", "Chrome, trình duyệt"],
    ["in-app", "Zalo, Facebook…"],
  ],
};

export function InstallGuideSheet() {
  const open = useInstallGuideOpen();
  const target = useInstallTarget();
  const shown = open && target !== null;
  useFocusAfterClose(shown);
  return (
    <BottomSheet open={shown} onClose={closeGuide} title={`Cài app ${APP_SHORT_NAME}`}>
      {target ? <Guide target={target} /> : null}
    </BottomSheet>
  );
}

/** Đóng hộp thì trình duyệt tự trả tiêu điểm về nút mở. Nút đó không còn (thanh mời vừa ẩn) ⇒ về nội dung chính,
 *  không cuộn trang. Effect của BottomSheet (con) chạy trước nên lúc này hộp đã đóng. */
function useFocusAfterClose(shown: boolean) {
  const wasShown = useRef(false);
  useEffect(() => {
    if (shown) {
      wasShown.current = true;
      return;
    }
    if (!wasShown.current) return;
    wasShown.current = false;
    const main = document.querySelector("main");
    if (document.activeElement !== document.body || !main) return;
    main.tabIndex = -1;
    main.focus({ preventScroll: true });
  }, [shown]);
}

function Guide({ target: { os, guide } }: { target: InstallTarget }) {
  const [picked, setPicked] = useState(guide);
  return (
    <div className="px-3">
      <p className="text-xs text-muted">Không giống máy bạn? Chọn đúng trình duyệt đang dùng:</p>
      <div className="mt-1.5 flex flex-wrap gap-2">
        {TABS[os].map(([id, label]) => (
          <button
            key={id}
            type="button"
            aria-pressed={id === picked}
            onClick={() => setPicked(id)}
            className={cn("min-h-10 rounded-full border px-3 text-sm focus-ring", id === picked ? "border-primary bg-primary font-semibold text-surface" : "border-border bg-surface")}
          >
            {label}
          </button>
        ))}
      </div>
      {picked === "in-app" ? <p className="mt-3 text-sm">Đang mở trong ứng dụng khác thì chưa cài được. Mở trang bằng {os === "ios" ? "Safari" : "Chrome"} trước:</p> : null}
      <ol className="mt-3 grid gap-3 sm:max-lg:grid-cols-[repeat(auto-fit,minmax(13rem,1fr))]">
        {stepsOf(picked, os).map((s, i) => (
          <li key={i} className="flex flex-col gap-2 rounded-xl border border-border p-3">
            <p className="flex gap-2 text-sm">
              <span aria-hidden className="grid size-6 shrink-0 place-items-center rounded-full bg-primary text-xs font-bold text-surface">
                {i + 1}
              </span>
              <span className="min-w-0">{s.text}</span>
            </p>
            <div className="mt-auto">{s.picture}</div>
          </li>
        ))}
      </ol>
      {picked === "chrome" ? <p className="mt-3 text-xs text-muted">Không thấy “Thêm vào MH chính” trong Chrome? Mở trang bằng Safari rồi làm theo.</p> : null}
      <Button variant="secondary" block className="mt-3" onClick={closeGuide}>
        Đóng
      </Button>
    </div>
  );
}

type Step = { text: React.ReactNode; picture: React.ReactNode };

function stepsOf(guide: InstallGuide, os: InstallTarget["os"]): Step[] {
  const addSteps: Step[] = [
    {
      text: (
        <>
          Kéo danh sách lên, chọn <b>Thêm vào MH chính</b> (Add to Home Screen). Chưa thấy thì bấm <b>Xem thêm</b> (View More).
        </>
      ),
      picture: <MenuPicture rows={["Sao chép", "Thêm dấu trang", "Thêm vào MH chính"]} glyph="plus" />,
    },
    {
      text: (
        <>
          Bấm <b>Thêm</b> (Add) ở góc trên. Có công tắc <b>Mở dưới dạng ứng dụng web</b> (Open as Web App) thì để bật.
        </>
      ),
      picture: <ConfirmPicture />,
    },
  ];
  if (guide === "safari-new") {
    return [
      {
        text: (
          <>
            Bấm nút <b>…</b> cạnh thanh địa chỉ, rồi chọn <b>Chia sẻ</b> (Share).
          </>
        ),
        picture: (
          <>
            <MenuPicture rows={["Chia sẻ", "Thêm dấu trang"]} glyph="share" highlight={0} />
            <BarPicture glyph="dots" />
          </>
        ),
      },
      ...addSteps,
    ];
  }
  if (guide === "safari") {
    return [
      {
        text: (
          <>
            Bấm nút <b>Chia sẻ</b> (Share) ở thanh dưới cùng.
          </>
        ),
        picture: <ToolbarPicture />,
      },
      ...addSteps,
    ];
  }
  if (guide === "ipad") {
    return [
      {
        text: (
          <>
            Bấm nút <b>Chia sẻ</b> (Share) ở góc trên bên phải màn hình.
          </>
        ),
        picture: <BarPicture glyph="share" />,
      },
      ...addSteps,
    ];
  }
  if (guide === "chrome") {
    return [
      {
        text: (
          <>
            Bấm nút <b>Chia sẻ</b> (Share) ở bên phải thanh địa chỉ.
          </>
        ),
        picture: <BarPicture glyph="share" />,
      },
      ...addSteps,
    ];
  }
  if (guide === "android") {
    return [
      {
        text: (
          <>
            Bấm nút menu <b>⋮</b> ở góc trên bên phải (Samsung Internet: <b>≡</b> ở thanh dưới).
          </>
        ),
        picture: <BarPicture glyph="more" />,
      },
      {
        text: (
          <>
            Chọn <b>Cài đặt ứng dụng</b> (Install app) hoặc <b>Thêm vào màn hình chính</b> (Add to Home screen).
          </>
        ),
        picture: <MenuPicture rows={["Dấu trang", "Cài đặt ứng dụng"]} glyph="plus" />,
      },
      { text: <>Bấm <b>Cài đặt</b> (Install) trong hộp hỏi. Biểu tượng app hiện ngoài màn hình.</>, picture: <ConfirmPicture action="Cài đặt" /> },
    ];
  }
  const browser = os === "ios" ? "Safari" : "Chrome";
  return [
    {
      text: (
        <>
          Bấm nút <b>⋯</b> hoặc <b>⋮</b> ở góc trên, chọn <b>Mở bằng trình duyệt</b> (Open in browser).
        </>
      ),
      picture: (
        <>
          <BarPicture glyph="dots" />
          <MenuPicture rows={["Mở bằng trình duyệt", "Gửi cho bạn bè"]} glyph="open" highlight={0} />
        </>
      ),
    },
    {
      text: (
        <>
          Không có mục đó thì chép link, mở <b>{browser}</b> rồi dán vào thanh địa chỉ.
        </>
      ),
      picture: <CopyLink />,
    },
    { text: <>Trong {browser}, bấm <b>Tải về</b> ở cuối màn hình để làm tiếp.</>, picture: <ConfirmPicture action="Tải về" /> },
  ];
}

function CopyLink() {
  const url = window.location.origin;
  return (
    <div className="flex items-center gap-2 rounded-lg bg-primary-softer p-2">
      <span className="min-w-0 flex-1 text-xs break-all select-all">{url}</span>
      <CopyButton text={url} label="link trang web" />
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Hình minh họa (trang trí: chữ của bước đã nói đủ)
// ---------------------------------------------------------------------------------------------

const GLYPHS = {
  // Ô có mũi tên đi lên: nút Chia sẻ
  share: "M8 10H6v10h12V10h-2M12 15V3M8.5 6.5 12 3l3.5 3.5",
  plus: "M4 4h16v16H4zM12 8v8M8 12h8",
  dots: "M6 12h.01M12 12h.01M18 12h.01",
  more: "M12 6h.01M12 12h.01M12 18h.01",
  open: "M13 5h6v6M19 5l-8 8M11 6H5v13h13v-6",
};

function Glyph({ name, className }: { name: keyof typeof GLYPHS; className?: string }) {
  const bold = name === "dots" || name === "more";
  return (
    <svg viewBox="0 0 24 24" className={cn("size-5", className)} fill="none" stroke="currentColor" strokeWidth={bold ? 3 : 1.8} strokeLinecap="round" strokeLinejoin="round">
      <path d={GLYPHS[name]} />
    </svg>
  );
}

/** Ô tròn vàng quanh nút cần bấm. */
function Target({ children }: { children: React.ReactNode }) {
  return <span className="grid size-9 shrink-0 place-items-center rounded-full bg-cta text-cta-fg ring-4 ring-cta/35">{children}</span>;
}

const frame = "rounded-lg border border-border bg-background p-2";
const address = "min-w-0 flex-1 truncate rounded-full bg-surface px-3 py-1.5 text-center text-xs text-muted";

function BarPicture({ glyph }: { glyph: keyof typeof GLYPHS }) {
  return (
    <div aria-hidden className={cn(frame, "mt-1.5 flex items-center gap-3 first:mt-0")}>
      <span className={address}>{window.location.host}</span>
      <Target>
        <Glyph name={glyph} />
      </Target>
    </div>
  );
}

function ToolbarPicture() {
  return (
    <div aria-hidden className={frame}>
      <p className={cn(address, "block")}>{window.location.host}</p>
      <div className="mt-2 flex items-center justify-around text-lg text-subtle">
        <span>‹</span>
        <span>›</span>
        <Target>
          <Glyph name="share" />
        </Target>
        <span className="h-4 w-5 rounded-sm border-2 border-current" />
        <span className="size-4 rounded-sm border-2 border-current" />
      </div>
    </div>
  );
}

function MenuPicture({ rows, glyph, highlight }: { rows: string[]; glyph: keyof typeof GLYPHS; highlight?: number }) {
  const on = highlight ?? rows.length - 1;
  return (
    <ul aria-hidden className={cn(frame, "mt-1.5 space-y-1 text-xs first:mt-0")}>
      {rows.map((r, i) => (
        <li key={r} className={cn("flex items-center justify-between gap-2 rounded-md px-2 py-1.5", i === on ? "bg-cta font-bold text-cta-fg" : "bg-surface text-muted")}>
          {r}
          {i === on ? <Glyph name={glyph} className="size-4" /> : null}
        </li>
      ))}
    </ul>
  );
}

function ConfirmPicture({ action = "Thêm" }: { action?: string }) {
  return (
    <div aria-hidden className={cn(frame, "flex items-center gap-2")}>
      {/* eslint-disable-next-line @next/next/no-img-element -- icon app do chính web vẽ */}
      <img src="/pwa-icon/192" alt="" width={36} height={36} className="size-9 rounded-lg" />
      <span className="min-w-0 flex-1 truncate text-xs font-semibold">{APP_SHORT_NAME}</span>
      <span className="rounded-full bg-cta px-3 py-1.5 text-xs font-bold text-cta-fg ring-4 ring-cta/35">{action}</span>
    </div>
  );
}
