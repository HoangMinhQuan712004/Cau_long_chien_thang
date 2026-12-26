import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/cn";
import { stepPeriod } from "@/lib/period";

// Thanh chọn kỳ Tuần / Tháng / Năm và kỳ trước / sau – dùng chung cho Bảng xếp hạng, màn hình TV và Video & kỷ lục.

export type Period = components["schemas"]["SpeedRanking"]["period"];
/** Kỳ đang xem (ngày đầu / cuối do server trả, giờ VN). */
export type Range = { period: Period; start: string; end: string };

export const PERIODS: { key: Period; label: string; noun: string }[] = [
  { key: "week", label: "Tuần", noun: "tuần" },
  { key: "month", label: "Tháng", noun: "tháng" },
  { key: "year", label: "Năm", noun: "năm" },
];
const dm = (d: string) => `${d.slice(8, 10)}/${d.slice(5, 7)}`;

/** Nhãn kỳ: "Tháng 10/2026" · "Năm 2026" · "01/10 – 07/10/2026". */
export function periodTitle(r: Range) {
  if (r.period === "month") return `Tháng ${r.start.slice(5, 7)}/${r.start.slice(0, 4)}`;
  if (r.period === "year") return `Năm ${r.start.slice(0, 4)}`;
  return `${dm(r.start)} – ${dm(r.end)}/${r.end.slice(0, 4)}`;
}

/** Phần chữ sau tên kỳ: "tháng 10/2026", "năm 2026", "tuần 01/10 – 07/10/2026". */
export const periodPhrase = (r: Range) => `${PERIODS.find((p) => p.key === r.period)?.noun ?? ""} ${periodTitle(r).replace(/^(Tháng|Năm) /, "")}`;

/** Nhãn cột thông tin của một cú trên bảng: "Hạng 2 tháng 12/2026". */
export const rankLabel = (rank: number, r: Range) => `Hạng ${rank} ${periodPhrase(r)}`;

export function PeriodTabs({ period, onPeriod }: { period: Period; onPeriod: (p: Period) => void }) {
  return (
    <div role="tablist" aria-label="Kỳ xếp hạng" className="flex shrink-0 rounded-full bg-surface/15 p-1">
      {PERIODS.map((x) => (
        <button
          key={x.key}
          type="button"
          role="tab"
          aria-selected={period === x.key}
          onClick={() => onPeriod(x.key)}
          className={cn("h-8 rounded-full px-2.5 text-xs font-semibold focus-ring sm:h-9 sm:px-4 sm:text-sm", period === x.key ? "bg-surface text-primary-hover" : "text-surface/80 hover:text-surface")}
        >
          {x.label}
        </button>
      ))}
    </div>
  );
}

/** ‹ Tháng 10/2026 ›. `onStep` nhận một ngày trong kỳ muốn xem. `anchor`: kỳ đang nhắm tới (có thể chưa tải xong, nhãn vẫn
 * là `range`); `today` (giờ VN, "" khi chưa biết) để không đi quá kỳ hiện tại. */
export function PeriodStepper({ range, anchor, today, onStep }: { range: Range; anchor: string | undefined; today: string; onStep: (date: string) => void }) {
  const at = anchor ?? range.start;
  const next = stepPeriod(range.period, at, 1);
  return (
    <div role="group" aria-label="Chọn kỳ" className="flex shrink-0 items-center gap-0.5 rounded-full bg-surface/15 p-1 sm:gap-1">
      <button type="button" aria-label="Kỳ trước" onClick={() => onStep(stepPeriod(range.period, at, -1))} className="grid size-7 place-items-center rounded-full hover:bg-surface/20 focus-ring sm:size-9">
        <span aria-hidden>‹</span>
      </button>
      <span className="min-w-20 text-center text-xs font-semibold sm:min-w-28 sm:text-sm" aria-live="polite">
        {periodTitle(range)}
      </span>
      <button
        type="button"
        aria-label="Kỳ sau"
        disabled={next > today}
        onClick={() => onStep(next)}
        className="grid size-7 place-items-center rounded-full hover:bg-surface/20 focus-ring disabled:opacity-40 disabled:hover:bg-transparent sm:size-9"
      >
        <span aria-hidden>›</span>
      </button>
    </div>
  );
}
