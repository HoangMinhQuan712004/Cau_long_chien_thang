"use client";

import { useEffect, useRef, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";
import { useDragScroll } from "@/hooks/use-drag-scroll";
import { useFromHtml } from "@/hooks/use-from-html";
import { cn } from "@/lib/cn";
import { formatVnd, vnMinutes } from "@/lib/format";

// CourtGrid (T-025 AC1): MỘT lưới đặt sân dùng chung cho /dat-san, /hoi-vien/dat-san và /admin/dat-san.
// Hàng = sân, cột = khung 1 giờ, cột "Sân" dính bên trái, cuộn ngang. Bấm ô trống để chọn / bỏ chọn (nhiều sân, nhiều giờ).
// Component không biết API nào: mỗi màn dựng `rows` bằng adapter của mình và quyết định bấm ô nào thì làm gì.
// Cuộn: vuốt (cảm ứng), Shift + lăn chuột, thanh cuộn mảnh, hoặc nhấn giữ chuột rồi kéo (kéo > 5px thì không chọn ô).

export type GridTone = "paid" | "unpaid" | "bad" | "mine" | "session" | "hold" | "booked";

export type GridBlock = {
  kind: "block";
  /** Cùng khóa ở các giờ liền nhau trên một sân ⇒ gộp thành một khối (khi `mergeBlocks`). */
  key: string;
  tone: GridTone;
  /** Mỗi phần tử một dòng chữ trong khối. */
  lines: ReactNode[];
  /** Mô tả cho trình đọc màn hình, ví dụ "sân của bạn, xem chi tiết" (lưới tự thêm tên sân + giờ). */
  aria: string;
  title?: string;
  /** Có ⇒ khối bấm được (nhận phần tử để trả focus khi đóng hộp thoại). */
  onClick?: (el: HTMLElement) => void;
  /** Viền đậm (ví dụ "Có vé"). */
  ring?: boolean;
  /** Làm mờ (bộ lọc "Chưa thanh toán"). */
  dim?: boolean;
  /** Tô sáng (sau khi tìm mã). */
  highlight?: boolean;
};

export type GridCell =
  | { kind: "off" } // không bán (xám)
  | { kind: "past" } // đã qua giờ
  | { kind: "free"; price?: number | null }
  | GridBlock;

export type GridRow = {
  code: string;
  name: string;
  /** Dòng phụ dưới tên sân (chỉ hiện ở cỡ "roomy"). */
  sub?: string;
  muted?: boolean;
  /** Ô theo giờ bắt đầu. Thiếu = không bán. */
  cells: Record<number, GridCell | undefined>;
};

export const cellKey = (code: string, hour: number) => `${code}|${hour}`;

const TONE: Record<GridTone, string> = {
  paid: "bg-blk-paid text-blk-paid-fg border-transparent",
  // Lưới khách: ô người khác đã đặt = đỏ san hô
  booked: "bg-cell-booked text-cell-booked-fg border-transparent",
  unpaid: "bg-blk-unpaid text-blk-unpaid-fg border-transparent",
  bad: "bg-blk-bad text-blk-bad-fg border-transparent bg-[repeating-linear-gradient(135deg,transparent_0_6px,rgb(0_0_0/0.08)_6px_8px)]",
  mine: "bg-blk-mine text-blk-mine-fg border-transparent",
  session: "bg-blk-session text-blk-session-fg border-transparent",
  hold: "border-dashed border-blk-hold-fg bg-surface text-blk-hold-fg",
};

const ARROWS: Record<string, [number, number]> = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] };
const pad2 = (n: number) => String(n).padStart(2, "0");
const hourLabel = (h: number) => `${h}h`;
/** Giá gọn trên ô: 60000 → "60k", 62500 → "62,5k" (đủ chữ trong ô nhỏ của lưới khách). */
const priceShort = (vnd: number) => `${(Math.round(vnd / 100) / 10).toLocaleString("vi-VN", { maximumFractionDigits: 1 })}k`;
const focusRing = "focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-primary";

type Props = {
  label: string;
  columns: number[];
  rows: GridRow[];
  /** Ô đang chọn, khóa `cellKey(code, hour)`. */
  selected: ReadonlySet<string>;
  /** false ⇒ ô trống chỉ xem (ngày đã qua, không đủ quyền…). */
  selectable: boolean;
  onToggle: (code: string, hour: number) => void;
  /** Esc: bỏ chọn tất cả. */
  onClear?: () => void;
  /** Đang tải / đang mở hộp thoại: khóa chọn ô. */
  busy?: boolean;
  mergeBlocks?: boolean;
  /** "compact": lưới khách (ô nhỏ); "roomy": lưới admin (ô to, đủ chỗ cho tên + SĐT). */
  size?: "compact" | "roomy";
  /** Vạch "bây giờ": giờ dạng số thực (14.5 = 14:30), null = ẩn. */
  nowAt?: number | null;
  /** Cuộn ngang tới cột giờ này khi `scrollKey` đổi (ví dụ đổi ngày). */
  scrollToHour?: number | null;
  /** Lưới khách: cuộn tới (giờ hiện tại − 1) khi `scrollKey` đổi và `true` (chỉ hôm nay). */
  scrollToNow?: boolean;
  scrollKey?: string;
  /** Lớp thêm cho khung cuộn (vd `md:min-h-0` khi lưới nằm trong cột flex cao bằng màn hình). */
  className?: string;
};

/**
 * Lưới nằm sẵn trong HTML (server dựng): đặt đúng vị trí cuộn ngay lúc lưới hiện, không đợi JS của trang rồi mới nhảy ngang.
 * Cùng phép tính với effect cuộn trong `CourtGrid` (giờ Việt Nam hiện tại − 1). Đoạn lưới về theo luồng, ban đầu còn ẩn
 * (bề rộng 0) ⇒ ResizeObserver chạy lúc nó có bề rộng, trước khi vẽ.
 */
const PLACE_SCRIPT = `(function(){
var s=document.currentScript,e=s&&s.parentElement;
if(!e||!window.ResizeObserver)return;
new ResizeObserver(function(_,o){
if(!e.clientWidth)return;
o.disconnect();
var c=e.querySelectorAll("[data-col]"),a=c[0],h=new Date(Date.now()+252e5).getUTCHours()-1;
var t=a&&e.querySelector('[data-col="'+Math.max(+a.dataset.col,h)+'"]');
if(t)e.scrollLeft=t.offsetLeft-a.offsetLeft-t.firstElementChild.offsetWidth/2-4;
}).observe(e);
})()`;

/**
 * Mốc trên thước giờ: vạch nhỏ nằm đúng ranh giới giờ (mép trái phần tử cha), nhãn căn giữa vạch.
 * Mốc đầu căn trái, mốc cuối căn phải theo vạch ⇒ nhãn không chui vào cột Sân, không thò khỏi mép khung, với mọi độ dài nhãn.
 */
function RulerMark({ label, edge, isNow }: { label: string; edge?: "start" | "end"; isNow: boolean }) {
  const shift = edge === "start" ? "" : edge === "end" ? "-translate-x-full" : "-translate-x-1/2";
  return (
    <>
      <span className={cn("absolute top-1.5 left-0 whitespace-nowrap", shift, isNow && "font-bold text-primary")}>{label}</span>
      <span aria-hidden className={cn("absolute bottom-0 left-0 h-1.5 w-px", shift, isNow ? "bg-primary" : "bg-border-strong")} />
    </>
  );
}

export function CourtGrid({
  label,
  columns,
  rows,
  selected,
  selectable,
  onToggle,
  onClear,
  busy = false,
  mergeBlocks = false,
  size = "compact",
  nowAt = null,
  scrollToHour = null,
  scrollToNow = false,
  scrollKey,
  className,
}: Props) {
  const roomy = size === "roomy";
  const first = columns[0] ?? 0;
  const gridRef = useRef<HTMLDivElement>(null);
  const { ref: scrollRef, isScrollable, isDragging } = useDragScroll<HTMLDivElement>({ axis: "both", inertia: true });

  // Lưới có sẵn trong HTML đã tự đặt vị trí cuộn (PLACE_SCRIPT): lần đầu không cuộn nữa, khách có thể vừa tự kéo
  const fromHtml = useFromHtml();
  const placed = useRef(fromHtml);

  // Cuộn tới giờ cần xem khi đổi ngày (admin: giờ hiện tại - 2 giờ)
  useEffect(() => {
    const sc = scrollRef.current;
    if (!sc) return;
    if (placed.current) {
      placed.current = false;
      return;
    }
    const target = scrollToNow ? Math.floor(vnMinutes(new Date().toISOString()) / 60) - 1 : scrollToHour;
    const el = target == null ? null : sc.querySelector<HTMLElement>(`[data-col="${Math.max(first, target)}"]`);
    const start = sc.querySelector<HTMLElement>(`[data-col="${first}"]`);
    // Lùi thêm nửa nhãn + 4px: nhãn căn giữa vạch của giờ đích không bị cột Sân che
    const halfLabel = el?.firstElementChild instanceof HTMLElement ? el.firstElementChild.offsetWidth / 2 + 4 : 0;
    sc.scrollLeft = el ? el.offsetLeft - (start?.offsetLeft ?? 0) - halfLabel : 0;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- chỉ cuộn khi đổi ngày, không giật mỗi lần tải lại lịch
  }, [scrollKey]);

  const focusCell = (r: number, h: number) => gridRef.current?.querySelector<HTMLElement>(`button[data-cell][data-r="${r}"][data-h="${h}"]`)?.focus();
  function onCellKey(e: KeyboardEvent, r: number, h: number) {
    const dir = ARROWS[e.key];
    if (!dir) return;
    e.preventDefault();
    let nr = r + dir[0];
    let nh = h + dir[1];
    while (nr >= 0 && nr < rows.length && nh >= first && nh < first + columns.length) {
      const el = gridRef.current?.querySelector<HTMLElement>(`button[data-cell][data-r="${nr}"][data-h="${nh}"]`);
      if (el) {
        focusCell(nr, nh);
        return;
      }
      nr += dir[0];
      nh += dir[1];
    }
  }

  const rowH = roomy ? "h-14 sm:h-16" : "h-11";
  // Lưới khách trên điện thoại: chữ và cột tên sân nhỏ hơn để thấy nhiều giờ hơn (người dùng 03/11)
  const cellText = roomy ? "text-2xs" : "text-[10px] sm:text-[11px]";
  // Đơn cũ trên sân ngừng: giữ màu gốc, phủ một lớp xám nhạt bán trong suốt; rê / focus bỏ lớp phủ để biết bấm được
  const MUTED_BLOCK = cn(
    "relative after:pointer-events-none after:absolute after:inset-0 after:bg-cell-off/45 after:transition-opacity",
    "hover:after:opacity-0 focus-visible:after:opacity-0 motion-reduce:after:transition-none",
  );
  const cellBase = `m-0.5 flex ${rowH} shrink-0 flex-col items-center justify-center rounded-md border ${cellText} leading-tight`;
  // Cột giờ giãn lấp đủ bề ngang khung (100cqw của khung cuộn), không nhỏ hơn --col-min ⇒ chỉ cuộn khi thiếu chỗ
  const vars = roomy
    ? "[--c0:5.5rem] [--col-min:4.75rem] sm:[--c0:8.5rem] sm:[--col-min:5.5rem] xl:[--c0:10rem]"
    : "[--c0:4.5rem] [--col-min:3.25rem] sm:[--c0:6.5rem] sm:[--col-min:3.5rem]";
  const gridStyle = { "--n": columns.length, "--col": "max(var(--col-min), calc((100cqw - var(--c0) - 1px) / var(--n)))" } as CSSProperties;
  const headH = roomy ? "h-10" : "h-8";

  return (
    <div
      ref={scrollRef}
      onKeyDown={(e) => {
        if (e.key === "Escape" && selected.size && onClear) {
          e.preventDefault();
          onClear();
        }
      }}
      // isolate: z-index của cột/hàng dính chỉ so trong lưới ⇒ không nổi đè header, ngăn kéo menu, popup của trang.
      // @container: cột giờ tính theo bề ngang khung; overscroll: vuốt ngang không kéo theo trang / nút Back.
      className={cn(
        "@container relative isolate overflow-auto overscroll-x-contain border border-border bg-surface [scrollbar-width:thin]",
        roomy ? "rounded-lg" : "max-h-[70dvh] rounded-xl",
        isScrollable && "cursor-grab",
        isDragging && "cursor-grabbing select-none [&_*]:cursor-grabbing!",
        busy && "opacity-60",
        className,
      )}
      aria-busy={busy}
    >
      {fromHtml && scrollToNow ? <script dangerouslySetInnerHTML={{ __html: PLACE_SCRIPT }} /> : null}
      <div ref={gridRef} role="group" aria-label={label} style={gridStyle} className={`relative min-w-max ${vars}`}>
        <div className={`sticky top-0 z-(--z-grid) flex ${headH} border-b border-border/60 bg-surface font-medium text-muted ${roomy ? "text-xs" : "text-[11px] sm:text-xs"}`}>
          <div className={`sticky left-0 z-40 flex w-(--c0) shrink-0 items-center bg-surface ${roomy ? "px-2 sm:px-3" : "pl-2 font-semibold"}`}>
            Sân
          </div>
          {columns.map((h) => (
            <div key={h} data-col={h} className="relative w-(--col) shrink-0">
              <RulerMark label={hourLabel(h)} edge={h === first ? "start" : undefined} isNow={nowAt != null && Math.floor(nowAt) === h} />
            </div>
          ))}
          {/* Vạch giờ đóng cửa: mốc kết thúc của cột cuối */}
          {columns.length ? (
            <div className="relative w-0 shrink-0">
              <RulerMark label={hourLabel(first + columns.length)} edge="end" isNow={false} />
            </div>
          ) : null}
        </div>

        {rows.map((row, r) => {
          const out: ReactNode[] = [];
          for (let i = 0; i < columns.length; ) {
            const h = columns[i];
            const cell = row.cells[h];
            const slot = `${row.name}, ${pad2(h)}:00 đến ${pad2(h + 1)}:00`;

            if (!cell || cell.kind === "off") {
              out.push(<div key={h} role="img" aria-label={`${slot}, không bán`} className={cn(cellBase, "w-[calc(var(--col)-0.25rem)] border-transparent", !row.muted && "bg-cell-off")} />);
              i++;
              continue;
            }
            if (cell.kind === "past") {
              out.push(<div key={h} role="img" aria-label={`${slot}, đã qua`} className={`${cellBase} w-[calc(var(--col)-0.25rem)] border-transparent bg-background`} />);
              i++;
              continue;
            }
            if (cell.kind === "block") {
              let span = 1;
              if (mergeBlocks) {
                while (i + span < columns.length) {
                  const next = row.cells[columns[i + span]];
                  if (next?.kind === "block" && next.key === cell.key) span++;
                  else break;
                }
              }
              const style: CSSProperties = { width: `calc(var(--col) * ${span} - 0.25rem)` };
              const cls = `${cellBase} ${TONE[cell.tone]} ${cell.ring ? "ring-2 ring-blk-session-fg ring-inset" : ""} ${cell.dim ? "opacity-35" : row.muted ? MUTED_BLOCK : ""} ${
                cell.highlight ? "outline-2 outline-offset-1 outline-primary" : ""
              } ${roomy ? "items-start gap-0.5 px-1.5 text-left sm:px-2" : "font-medium"} min-w-0 overflow-hidden`;
              const aria = `${row.name}, ${pad2(h)}:00 đến ${pad2(h + span)}:00, ${cell.aria}`;
              const body = cell.lines.map((l, k) => (
                <span key={k} className={roomy ? (k === 0 ? "line-clamp-2 max-w-full text-xs leading-tight font-semibold break-words" : "max-w-full truncate empty:hidden") : "line-clamp-2 max-w-full text-center leading-tight break-words"}>
                  {l}
                </span>
              ));
              out.push(
                cell.onClick ? (
                  <button
                    key={h}
                    type="button"
                    style={style}
                    aria-label={aria}
                    title={cell.title}
                    data-block={cell.key}
                    onClick={(e) => cell.onClick?.(e.currentTarget)}
                    className={`${cls} cursor-pointer ${focusRing}`}
                  >
                    {body}
                  </button>
                ) : (
                  <div key={h} role="img" aria-label={aria} title={cell.title} data-block={cell.key} style={style} className={cls}>
                    {body}
                  </div>
                ),
              );
              i += span;
              continue;
            }

            // Ô trống
            const on = selected.has(cellKey(row.code, h));
            const lock = !selectable || busy;
            out.push(
              <button
                key={h}
                type="button"
                data-cell
                data-r={r}
                data-h={h}
                onClick={() => !lock && onToggle(row.code, h)}
                onKeyDown={(e) => onCellKey(e, r, h)}
                aria-pressed={on}
                aria-disabled={lock || undefined}
                aria-label={`${slot}, trống${cell.price != null ? `, ${formatVnd(cell.price)}` : ""}`}
                title={cell.price != null ? formatVnd(cell.price) : undefined}
                className={`${cellBase} touch-manipulation select-none w-[calc(var(--col)-0.25rem)] font-medium ${
                  on ? (roomy ? "border-primary bg-primary text-white" : "border-2 border-sel-edge bg-sel font-bold text-sel-edge") : `border-border bg-surface ${lock ? "" : "hover:bg-primary-softer"}`
                } ${lock ? "cursor-default" : "cursor-pointer"} ${focusRing}`}
              >
                {on ? <span aria-hidden>✓</span> : null}
                {/* Giá từng giờ hiện ngay trên ô (cả lưới khách) ⇒ thấy giờ nào rẻ / cao điểm mà không phải rê chuột */}
                {cell.price != null ? <span className={`tabular-nums ${roomy ? "text-2xs" : "font-normal"} ${on ? "" : "text-muted"}`}>{priceShort(cell.price)}</span> : null}
              </button>,
            );
            i++;
          }
          return (
            // Sân ngừng: nền xám liền một dải (cả cột tên, cả khe giữa ô); khối đơn cũ vẫn nổi trên nền
            <div key={row.code} className={cn("flex border-t border-border/60", row.muted && "bg-cell-off")}>
              {/* -mt-px + viền riêng trên nền đặc: phủ viền trên của hàng để đường giờ hiện tại không lộ qua khe giữa các hàng */}
              <div className={`sticky left-0 z-20 -mt-px flex w-(--c0) border-t border-border/60 shrink-0 ${roomy ? "flex-col justify-center gap-0.5 border-r border-border px-2 text-sm sm:px-3" : "items-center overflow-hidden pr-2 pl-2 text-xs shadow-[3px_0_5px_-3px_rgb(20_40_30/0.18)] sm:text-sm"} ${row.muted ? "bg-cell-off text-muted" : "bg-surface"} font-medium`}>
                <span className={roomy ? "line-clamp-2 leading-tight font-semibold break-words" : "truncate"}>{row.name}</span>
                {roomy && row.sub ? <span className="line-clamp-2 text-xs font-normal break-words text-muted">{row.sub}</span> : null}
              </div>
              {out}
            </div>
          );
        })}

        {/* Đường giờ hiện tại: z-10 – trên ô booking, dưới cột sân dính (z-20) và hàng tiêu đề (--z-grid = 30 / z-40) */}
        {nowAt != null && nowAt >= first && nowAt <= first + columns.length ? (
          <div
            aria-hidden
            className={`pointer-events-none absolute bottom-0 z-10 w-px bg-danger ${roomy ? "top-10" : "top-6"}`}
            style={{ left: `calc(var(--c0) + var(--col) * ${(nowAt - first).toFixed(3)})` }}
          />
        ) : null}
      </div>
    </div>
  );
}
