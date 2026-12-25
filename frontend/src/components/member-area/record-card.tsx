"use client";

import { useEffect, useState } from "react";
import { Avatar } from "@/components/member-area/avatar";
import type { RecordBreakItem } from "@/components/records/requests";
import { RacketIcon } from "@/components/ui/icons";
import { cn } from "@/lib/cn";
import { formatDayMonth, formatTime, vnDate, weekdayIndex } from "@/lib/format";
import { labelParts } from "@/lib/tv";

// Thẻ kỷ lục bên cạnh trình phát (T-048 AC2, AC4): phần đầu vàng (số km/h có vệt sáng lướt + sao nháy), người phá kỷ lục
// + số trận thắng / tổng số trận trong Lịch sử chơi, Vợt / Sân / Thời điểm. Quyền riêng tư do server quyết định (T-030): trường null thì ẩn cả mục.

const WEEKDAY = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"];
const when = (iso: string) => `${WEEKDAY[weekdayIndex(vnDate(iso))]} ${formatDayMonth(vnDate(iso))} · ${formatTime(iso)}`;

const PinIcon = () => (
  <svg viewBox="0 0 24 24" className="size-4 shrink-0" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
    <path d="M12 21s7-6.2 7-11.5a7 7 0 0 0-14 0C5 14.8 12 21 12 21z" />
    <circle cx="12" cy="9.5" r="2.5" />
  </svg>
);
const CalendarIcon = () => (
  <svg viewBox="0 0 24 24" className="size-4 shrink-0" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
    <rect x="3.5" y="5" width="17" height="15" rx="2" />
    <path d="M3.5 10h17M8 3v4M16 3v4" />
  </svg>
);
export const CrownIcon = ({ className }: { className?: string }) => (
  <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" aria-hidden>
    <path d="m3 8 4.5 4L12 5l4.5 7L21 8l-2 11H5z" />
  </svg>
);
const TrendIcon = () => (
  <svg viewBox="0 0 24 24" className="size-3.5 shrink-0" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <path d="m3 17 6-6 4 4 8-8M15 7h6v6" />
  </svg>
);
const STAR_PATH = "M12 0C12.9 8.1 15.9 11.1 24 12C15.9 12.9 12.9 15.9 12 24C11.1 15.9 8.1 12.9 0 12C8.1 11.1 11.1 8.1 12 0Z";

/** Sao 4 cánh quanh số (như ảnh mẫu): `gold` = ruột vàng nhạt, viền vàng, quầng sáng; `dark` = nâu đậm nhỏ.
 * Luôn hiện, nháy sáng ↔ dịu; `delay` (s) cho các sao lệch nhịp. Giảm chuyển động ⇒ đứng yên. */
export function GlintStar({ className, tone, delay }: { className: string; tone: "gold" | "dark"; delay: number }) {
  return (
    <svg
      viewBox="0 0 24 24"
      aria-hidden
      className={cn(
        "pointer-events-none absolute animate-star-glint",
        tone === "gold"
          ? "fill-[color-mix(in_srgb,var(--accent)_45%,white)] stroke-cta drop-shadow-[0_0_0.3rem_var(--cta)]"
          : "fill-[color-mix(in_srgb,var(--accent)_45%,black)]",
        className,
      )}
      strokeWidth={tone === "gold" ? 1.2 : 0}
      style={{ animationDelay: `${delay}s` }}
    >
      <path d={STAR_PATH} />
    </svg>
  );
}

/** Số chạy tăng dần tới `target` (~0,9 s, chậm dần) mỗi khi `target` đổi; giảm chuyển động ⇒ hiện ngay. */
function useCountUp(target: number, ms = 900): number {
  const [value, setValue] = useState(target);
  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const from = reduce ? target : Math.round(target * 0.6);
    const start = performance.now();
    let frame = 0;
    const tick = (now: number) => {
      const p = reduce ? 1 : Math.min(1, (now - start) / ms);
      setValue(Math.round(from + (target - from) * (1 - (1 - p) ** 3)));
      if (p < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, ms]);
  return value;
}

/** Vòng tỷ lệ thắng mọi thời gian trong Lịch sử chơi: cung xanh = phần thắng, % ở giữa. */
function WinRing({ rate, className = "size-9", textClass = "text-[0.625rem]" }: { rate: number; className?: string; textClass?: string }) {
  const r = 22;
  const c = 2 * Math.PI * r;
  return (
    <div role="meter" aria-label="Tỷ lệ thắng trong Lịch sử chơi" aria-valuemin={0} aria-valuemax={100} aria-valuenow={rate} className={cn("relative grid shrink-0 place-items-center", className)}>
      <svg viewBox="0 0 56 56" className="absolute inset-0 size-full -rotate-90" aria-hidden>
        <circle cx="28" cy="28" r={r} fill="none" strokeWidth="5" className="stroke-border" />
        <circle cx="28" cy="28" r={r} fill="none" strokeWidth="5" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - rate / 100)} className="stroke-primary transition-[stroke-dashoffset] duration-500 motion-reduce:transition-none" />
      </svg>
      <b className={cn("relative tabular-nums", textClass)}>{rate}%</b>
    </div>
  );
}

/** Ô Vợt / Sân / Thời điểm (`gold`: nền vàng nhạt cho ô vợt). */
function InfoTile({ icon, label, gold = false, children }: { icon: React.ReactNode; label: string; gold?: boolean; children: React.ReactNode }) {
  return (
    <div className={cn("min-w-0 rounded-xl px-3 py-1", gold ? "bg-accent-soft" : "bg-primary-softer")}>
      <p className={cn("flex items-center gap-1.5 text-xs", gold ? "font-semibold text-accent-fg" : "text-muted")}>
        {icon}
        {label}
      </p>
      <p className="mt-0.5 font-semibold break-words">{children}</p>
    </div>
  );
}

/** Thẻ "Kỷ lục hiện tại" / "Kỷ lục ngày dd/mm" bên cạnh trình phát. Máy tính: phần thân gọn, phần đầu vàng giãn ra
 * cho thẻ cao bằng video 16:9 (không cắt video); thẻ nhiều chữ hơn thì cao hơn video một chút. */
const labelOf = (item: RecordBreakItem) => (item.is_current ? "Kỷ lục hiện tại" : `Kỷ lục ngày ${formatDayMonth(item.label_date)}`);
const deltaOf = (item: RecordBreakItem) =>
  item.is_baseline || item.delta_kmh === null ? "Mốc đầu" : `+${item.delta_kmh} km/h${item.previous_kmh !== null ? ` · phá kỷ lục ${item.previous_kmh} km/h` : ""}`;

export function RecordCard({ item, label: labelText }: { item: RecordBreakItem; /** Thay nhãn mặc định (vd. "Kỷ lục tháng 12/2026" khi xem theo kỳ) */ label?: string }) {
  const label = labelText ?? labelOf(item);
  const stats = item.play_stats;
  const speed = useCountUp(item.speed_kmh);
  const delta = deltaOf(item);
  return (
    <section aria-label={label} className="flex h-full flex-col overflow-hidden rounded-2xl bg-surface text-foreground shadow-card ring-2 ring-cta/80">
      {/* Phần đầu: nền vàng chuyển sắc + vệt sáng chéo + sao lấp lánh, căn giữa */}
      <div className="relative flex flex-1 flex-col items-center justify-center overflow-hidden text-center bg-linear-to-br from-accent-soft to-[color-mix(in_srgb,var(--accent)_38%,white)] px-5 py-2.5">
        {/* Một vạch sáng chéo hai mép song song bên phải (như ảnh mẫu); tràn qua mép trên / dưới để hai đầu không bị cắt lệch */}
        <span aria-hidden className="pointer-events-none absolute -inset-y-4 right-14 w-14 skew-x-[-20deg] bg-linear-to-b from-surface/60 via-surface/35 to-surface/15" />
        <p className="relative inline-flex items-center gap-1.5 rounded-full bg-cta px-4 py-0.5 text-sm font-bold tracking-wide text-cta-fg uppercase shadow-sm">
          <CrownIcon className="size-4.5" />
          {label}
        </p>
        <p className="relative mt-3 flex items-baseline justify-center gap-2.5">
          {/* Số chạy lên chỉ để nhìn; trình đọc màn hình đọc giá trị cuối */}
          <span className="relative">
            {/* 4 sao sát số (kiểu ảnh mẫu): vàng dưới chân số đầu · nâu nhỏ trên số · nâu nhỏ góc trên phải số · vàng lớn trên chữ km/h */}
            <GlintStar tone="gold" className="bottom-1 -left-4 size-4" delay={0} />
            <GlintStar tone="dark" className="-top-2 left-1/3 size-2" delay={0.6} />
            <GlintStar tone="gold" className="-top-1 -right-9 size-5" delay={0.9} />
            <GlintStar tone="dark" className="top-1 -right-2 size-2.5" delay={1.3} />
            <span aria-hidden className="bg-linear-to-b from-cta to-[color-mix(in_srgb,var(--accent)_55%,black)] bg-clip-text pb-1 font-serif text-[4.5rem] leading-none font-black text-transparent tabular-nums drop-shadow-sm">
              {speed}
            </span>
            {/* Vệt sáng chỉ lướt trong nét chữ số: lớp chữ trùng khít phía trên, nền là dải sáng chéo cắt theo chữ */}
            <span
              aria-hidden
              className="absolute inset-0 animate-shine-text bg-[linear-gradient(110deg,transparent_36%,var(--surface)_50%,transparent_64%)] bg-size-[250%_100%] bg-clip-text pb-1 font-serif text-[4.5rem] leading-none font-black text-transparent tabular-nums motion-reduce:hidden"
            >
              {speed}
            </span>
            <span className="sr-only">{item.speed_kmh}</span>
          </span>
          <span className="text-2xl font-semibold text-muted">km/h</span>
        </p>
        <p className="relative mt-2 inline-flex max-w-full items-center gap-1.5 rounded-full border border-cta bg-surface px-3 py-1 text-xs font-semibold text-accent-fg">
          <TrendIcon />
          <span className="truncate">{delta}</span>
        </p>
      </div>

      <div className="flex flex-col gap-2 px-4 pt-2.5 pb-4 sm:px-5">
        <div className="flex items-center gap-3">
          {/* Avatar viền vàng; vương miện khi đang giữ kỷ lục */}
          <div className="relative shrink-0 pt-2.5">
            {item.is_current ? <CrownIcon className="absolute top-0 left-4 z-10 size-7 -rotate-12 fill-cta text-cta-fg/60" /> : null}
            <div className="rounded-full bg-cta p-1 shadow-card">
              <Avatar url={item.avatar_url} name={item.display_name} size={52} />
            </div>
          </div>
          <div className="min-w-0 flex-1">
            {/* Tên không bao giờ bị cắt: đủ chỗ thì một hàng, màn hẹp tự xuống dòng; "Bạn" nằm cạnh biệt danh để tên đủ chỗ */}
            <p className="text-lg leading-tight font-bold break-words">
              {item.display_name}
            </p>
            {item.nickname || item.is_me ? (
              <p className="mt-0.5 flex items-center gap-2 text-sm">
                {item.nickname ? <span className="truncate font-semibold text-accent-fg">“{item.nickname}”</span> : null}
                {item.is_me ? <span className="shrink-0 rounded-full bg-primary-softer px-2 py-0.5 text-xs font-semibold text-primary">Bạn</span> : null}
              </p>
            ) : null}
            <p className="text-sm text-muted">{item.tier ? `Hội viên · Trình độ ${item.tier}` : "Hội viên"}</p>
          </div>
          {/* Số trận thắng / tổng số trận mọi thời gian (người dùng 16/11: không hiện số thua); chưa có trận / ẩn danh ⇒ ẩn */}
          {stats ? (
            <div className="flex shrink-0 flex-col items-center gap-0.5" title={`${stats.matches} trận trong Lịch sử chơi`}>
              <WinRing rate={Math.round((stats.wins / stats.matches) * 100)} />
              {/* 2 dòng ngắn ⇒ cột chỉ rộng bằng vòng, nhường chỗ cho tên */}
              <p className="text-center text-[0.6875rem] leading-tight whitespace-nowrap tabular-nums">
                <b className="block text-primary">{stats.wins} thắng</b>
                <span className="text-muted">/ {stats.matches} trận</span>
              </p>
            </div>
          ) : null}
        </div>

        {/* Vợt / Sân / Thời điểm: cùng một kiểu ô; vợt trọn hàng, nền vàng nhạt cho nổi, tên dài tối đa 2 dòng */}
        <div className="grid grid-cols-2 gap-2 text-sm">
          {item.racket ? (
            <div className="col-span-2">
              <InfoTile icon={<RacketIcon size={16} />} label="Vợt phá kỷ lục" gold>
                <span className="line-clamp-2" title={item.racket}>
                  {item.racket}
                </span>
              </InfoTile>
            </div>
          ) : null}
          {item.resource_name ? (
            <InfoTile icon={<PinIcon />} label="Sân">
              {item.resource_name}
            </InfoTile>
          ) : null}
          <div className={item.resource_name ? undefined : "col-span-2"}>
            <InfoTile icon={<CalendarIcon />} label="Thời điểm">
              <span className="tabular-nums">{when(item.measured_at)}</span>
            </InfoTile>
          </div>
        </div>
      </div>
    </section>
  );
}

/** Cột thông tin kín chiều cao bên phải video khi toàn màn hình (người dùng 14/12: video ~70%, thông tin ~30%):
 * phần trên vàng cao vừa nội dung (nhãn, km/h cỡ lớn, chênh lệch – người dùng 14/12: không để khoảng trống), phần dưới trắng (người phá kỷ lục, tỷ lệ thắng, Vợt / Sân / Thời điểm).
 * Cỡ chữ theo bề cao màn hình (vh) để vừa cả màn 768px lẫn 1080px. Cùng dữ liệu và quy tắc ẩn như RecordCard.
 * Điện thoại dựng dọc hẹp (`max-sm:portrait`, người dùng 21/12): bản gọn — khung vàng và chữ nhỏ lại (số km/h, tên người),
 * cột nằm dưới video, đủ nội dung (nhãn, tốc độ, mức phá kỷ lục, tên, tỷ lệ thắng, Vợt / Sân / Thời điểm); bản máy tính giữ nguyên.
 * Màn thấp dưới 500px (`[@media(max-height:31.25rem)_and_(orientation:landscape)]`, điện thoại xoay ngang 22/12): bản gọn hơn nữa, cùng nội dung,
 * vừa chiều cao 390px không phải cuộn ở 844x390, không rộng hơn cột hiện tại (video không nhỏ đi). */
export function RecordPanel({
  item,
  label: labelText,
  showDelta = true,
  hint = "Esc hoặc nút ⛶ để thoát toàn màn hình",
}: {
  item: RecordBreakItem;
  /** Thay nhãn "Kỷ lục hiện tại / Kỷ lục ngày …" (vd. "Kỷ lục mới" ở màn chúc mừng, "Kỷ lục tháng 12/2026" khi xem theo kỳ) */
  label?: string;
  /** false: ẩn dòng "+n km/h · phá kỷ lục …" (cú đập không phải lần phá kỷ lục chung) */
  showDelta?: boolean;
  hint?: string;
}) {
  const label = labelText ?? labelOf(item);
  const stats = item.play_stats;
  const speed = useCountUp(item.speed_kmh);
  return (
    <section aria-label={label} className="flex h-full min-h-0 flex-col bg-surface text-foreground">
      <div className="relative flex shrink-0 flex-col items-center overflow-hidden bg-linear-to-br from-accent-soft to-[color-mix(in_srgb,var(--accent)_40%,white)] px-6 pt-[max(4.5rem,7vh)] pb-[4vh] text-center max-sm:portrait:px-4 max-sm:portrait:pt-3 max-sm:portrait:pb-3 [@media(max-height:31.25rem)_and_(orientation:landscape)]:px-3 [@media(max-height:31.25rem)_and_(orientation:landscape)]:pt-10 [@media(max-height:31.25rem)_and_(orientation:landscape)]:pb-2">
        <span aria-hidden className="pointer-events-none absolute -inset-y-10 right-20 w-20 skew-x-[-20deg] bg-linear-to-b from-surface/60 via-surface/30 to-surface/10" />
        <p className="relative inline-flex items-center gap-2 rounded-full bg-cta px-5 py-1.5 text-[clamp(0.875rem,1.9vh,1.3rem)] font-extrabold tracking-wide text-cta-fg uppercase shadow-sm max-sm:portrait:gap-1.5 max-sm:portrait:px-3.5 max-sm:portrait:py-0.5 max-sm:portrait:text-xs [@media(max-width:378px)_and_(orientation:portrait)]:mt-9 [@media(max-height:31.25rem)_and_(orientation:landscape)]:gap-1.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:px-3 [@media(max-height:31.25rem)_and_(orientation:landscape)]:py-0.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-xs">
          <CrownIcon className="size-[1.2em]" />
          {label}
        </p>
        <p className="relative mt-[2vh] flex items-baseline justify-center gap-3 max-sm:portrait:mt-1.5 max-sm:portrait:gap-1.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:mt-1 [@media(max-height:31.25rem)_and_(orientation:landscape)]:gap-1.5">
          <span className="relative">
            <GlintStar tone="gold" className="bottom-[0.15em] -left-8 size-7 max-sm:portrait:hidden [@media(max-height:31.25rem)_and_(orientation:landscape)]:hidden" delay={0} />
            <GlintStar tone="dark" className="-top-3 left-1/3 size-3 max-sm:portrait:hidden [@media(max-height:31.25rem)_and_(orientation:landscape)]:hidden" delay={0.6} />
            <GlintStar tone="gold" className="-top-2 -right-14 size-9 max-sm:portrait:hidden [@media(max-height:31.25rem)_and_(orientation:landscape)]:hidden" delay={0.9} />
            <span aria-hidden className="bg-linear-to-b from-cta to-[color-mix(in_srgb,var(--accent)_55%,black)] bg-clip-text pb-1 font-serif text-[clamp(4.5rem,16vh,11rem)] leading-none font-black text-transparent tabular-nums drop-shadow-sm max-sm:portrait:pb-0.5 max-sm:portrait:text-[3rem] [@media(max-height:31.25rem)_and_(orientation:landscape)]:pb-0.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-[2.5rem]">
              {speed}
            </span>
            <span
              aria-hidden
              className="absolute inset-0 animate-shine-text bg-[linear-gradient(110deg,transparent_36%,var(--surface)_50%,transparent_64%)] bg-size-[250%_100%] bg-clip-text pb-1 font-serif text-[clamp(4.5rem,16vh,11rem)] leading-none font-black text-transparent tabular-nums motion-reduce:hidden max-sm:portrait:pb-0.5 max-sm:portrait:text-[3rem] [@media(max-height:31.25rem)_and_(orientation:landscape)]:pb-0.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-[2.5rem]"
            >
              {speed}
            </span>
            <span className="sr-only">{item.speed_kmh}</span>
          </span>
          <span className="text-[clamp(1.5rem,3.7vh,2.5rem)] font-semibold text-muted max-sm:portrait:text-lg [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-sm">km/h</span>
        </p>
        {showDelta ? (
          <p className="relative mt-[2vh] inline-flex max-w-full items-center gap-2 rounded-full border-[1.5px] border-cta bg-surface px-5 py-2 text-[clamp(0.875rem,1.85vh,1.25rem)] font-semibold text-accent-fg max-sm:portrait:mt-1.5 max-sm:portrait:gap-1.5 max-sm:portrait:px-3 max-sm:portrait:py-0.5 max-sm:portrait:text-xs [@media(max-height:31.25rem)_and_(orientation:landscape)]:mt-1 [@media(max-height:31.25rem)_and_(orientation:landscape)]:gap-1.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:px-3 [@media(max-height:31.25rem)_and_(orientation:landscape)]:py-0.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-xs">
            <TrendIcon />
            <span className="truncate">{deltaOf(item)}</span>
          </p>
        ) : null}
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-[2vh] overflow-y-auto px-[clamp(1.25rem,1.7vw,2rem)] pt-[2.5vh] pb-[2vh] max-sm:portrait:gap-2 max-sm:portrait:px-4 max-sm:portrait:pt-2.5 max-sm:portrait:pb-3 [@media(max-height:31.25rem)_and_(orientation:landscape)]:gap-1.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:px-3 [@media(max-height:31.25rem)_and_(orientation:landscape)]:pt-2 [@media(max-height:31.25rem)_and_(orientation:landscape)]:pb-2">
        {/* Ba khối chia đều khoảng trống còn lại (không dồn hết xuống đáy), dòng nhắc Esc nằm cuối */}
        <div className="flex flex-1 flex-col justify-evenly gap-[2.5vh] max-sm:portrait:flex-none max-sm:portrait:justify-start max-sm:portrait:gap-2 [@media(max-height:31.25rem)_and_(orientation:landscape)]:flex-none [@media(max-height:31.25rem)_and_(orientation:landscape)]:justify-start [@media(max-height:31.25rem)_and_(orientation:landscape)]:gap-1.5">
          <div className="flex items-center gap-5 max-sm:portrait:gap-3 [@media(max-height:31.25rem)_and_(orientation:landscape)]:gap-2.5">
            <div className="relative shrink-0 pt-3 max-sm:portrait:pt-2 [@media(max-height:31.25rem)_and_(orientation:landscape)]:pt-1.5">
              {item.is_current ? <CrownIcon className="absolute top-0 left-6 z-10 size-9 -rotate-12 fill-cta text-cta-fg/60 max-sm:portrait:left-4 max-sm:portrait:size-6 [@media(max-height:31.25rem)_and_(orientation:landscape)]:left-3 [@media(max-height:31.25rem)_and_(orientation:landscape)]:size-5" /> : null}
              <div className="rounded-full bg-cta p-1.5 shadow-card [@media(max-height:31.25rem)_and_(orientation:landscape)]:p-1">
                <Avatar url={item.avatar_url} name={item.display_name} size={88} className="max-sm:portrait:size-12! max-sm:portrait:text-xl! [@media(max-height:31.25rem)_and_(orientation:landscape)]:size-9! [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-sm!" />
              </div>
            </div>
            <div className="min-w-0 flex-1">
              <p className="text-[clamp(1.375rem,3.1vh,2.125rem)] leading-tight font-bold break-words max-sm:portrait:text-lg [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-base">{item.display_name}</p>
              {item.nickname || item.is_me ? (
                <p className="mt-1 flex items-center gap-2 text-base max-sm:portrait:mt-0.5 max-sm:portrait:gap-1.5 max-sm:portrait:text-sm [@media(max-height:31.25rem)_and_(orientation:landscape)]:mt-0 [@media(max-height:31.25rem)_and_(orientation:landscape)]:gap-1 [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-xs">
                  {item.nickname ? <span className="truncate font-semibold text-accent-fg">“{item.nickname}”</span> : null}
                  {item.is_me ? <span className="shrink-0 rounded-full bg-primary-softer px-3 py-0.5 text-sm font-semibold text-primary max-sm:portrait:px-2 max-sm:portrait:text-xs [@media(max-height:31.25rem)_and_(orientation:landscape)]:px-1.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:py-0 [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-[0.625rem]">Bạn</span> : null}
                </p>
              ) : null}
              <p className="mt-0.5 text-lg text-muted max-sm:portrait:text-xs [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-xs">{item.tier ? `Hội viên · Trình độ ${item.tier}` : "Hội viên"}</p>
            </div>
          </div>

          {stats ? (
            <div className="flex items-center gap-5 rounded-2xl bg-primary-softer px-5 py-[1.6vh] max-sm:portrait:gap-3 max-sm:portrait:rounded-xl max-sm:portrait:px-3 max-sm:portrait:py-1.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:gap-2 [@media(max-height:31.25rem)_and_(orientation:landscape)]:rounded-lg [@media(max-height:31.25rem)_and_(orientation:landscape)]:px-2.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:py-1">
              <WinRing rate={Math.round((stats.wins / stats.matches) * 100)} className="size-[clamp(3.5rem,7vh,4.75rem)] max-sm:portrait:size-9 [@media(max-height:31.25rem)_and_(orientation:landscape)]:size-7" textClass="text-base max-sm:portrait:text-[0.5625rem] [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-[0.5rem]" />
              <div className="min-w-0">
                <p className="text-base text-muted max-sm:portrait:text-xs [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-[0.6875rem]">Tỷ lệ thắng trong Lịch sử chơi</p>
                <p className="text-[clamp(1.25rem,2.4vh,1.6rem)] font-bold tabular-nums max-sm:portrait:text-base [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-sm">
                  <span className="text-primary">{stats.wins} thắng</span> / {stats.matches} trận
                </p>
              </div>
            </div>
          ) : null}

          <div className="grid grid-cols-2 gap-3 max-sm:portrait:gap-2 [@media(max-height:31.25rem)_and_(orientation:landscape)]:gap-1.5">
            {item.racket ? (
              <div className="col-span-2">
                <PanelTile icon={<RacketIcon size={18} />} label="Vợt phá kỷ lục" gold>
                  <span className="line-clamp-2" title={item.racket}>
                    {item.racket}
                  </span>
                </PanelTile>
              </div>
            ) : null}
            {item.resource_name ? (
              <PanelTile icon={<PinIcon />} label="Sân">
                {item.resource_name}
              </PanelTile>
            ) : null}
            <div className={item.resource_name ? undefined : "col-span-2"}>
              <PanelTile icon={<CalendarIcon />} label="Thời điểm">
                <span className="tabular-nums">{when(item.measured_at)}</span>
              </PanelTile>
            </div>
          </div>
        </div>
        {hint ? <p className="text-center text-sm text-muted max-sm:portrait:hidden [@media(max-height:31.25rem)_and_(orientation:landscape)]:hidden">{hint}</p> : null}
      </div>
    </section>
  );
}

/** Cột thông tin ở màn chúc mừng trên TV: cùng nội dung và quy tắc ẩn như RecordPanel, nhưng TV không ai cuộn được nên mọi
 * ô phải nằm trọn trong cột. Mọi cỡ viết bằng em trên cỡ chữ gốc tính theo chính cột (cqh / cqw, không theo cả màn): cột
 * đứng (TV ngang) ở 1920x1080 ra đúng 18px như trước; cột nằm ngang (TV dọc, cột chỉ cao nửa màn) chia hai: số bên trái,
 * người bên phải. Tên dài: chữ nhỏ lại, tối đa 2 hàng. */
export function TvRecordPanel({ item, label, showDelta }: { item: RecordBreakItem; label: string; showDelta: boolean }) {
  const stats = item.play_stats;
  const speed = useCountUp(item.speed_kmh);
  const [head, tail] = labelParts(label);
  return (
    <section aria-label={label} className="absolute inset-0 bg-surface text-foreground [container-type:size]">
      <div className="flex h-full flex-col overflow-hidden text-[min(1.667cqh,3.35cqw)] [@container(orientation:landscape)]:flex-row [@container(orientation:landscape)]:text-[min(2.2cqh,1.95cqw)]">
        <div className="relative flex shrink-0 flex-col items-center overflow-hidden bg-linear-to-br from-accent-soft to-[color-mix(in_srgb,var(--accent)_40%,white)] px-[1.5em] pt-[4.5em] pb-[2.4em] text-center [@container(orientation:landscape)]:w-[48%] [@container(orientation:landscape)]:justify-center [@container(orientation:landscape)]:pt-[1.5em] [@container(orientation:landscape)]:pb-[1.5em]">
          <span aria-hidden className="pointer-events-none absolute -inset-y-[2em] right-[5em] w-[5em] skew-x-[-20deg] bg-linear-to-b from-surface/60 via-surface/30 to-surface/10" />
          <p className="relative text-[1.14em] font-extrabold tracking-wide uppercase">
            <span className="inline-block rounded-[1.6em] bg-cta px-[1.1em] py-[0.33em] text-cta-fg shadow-sm">
              {/* Vương miện đi liền chữ đầu; phải xuống hàng thì chỉ ngắt trước "tháng" / "năm" */}
              <span className="whitespace-nowrap">
                <CrownIcon className="mr-[0.45em] inline size-[1.2em] align-[-0.2em]" />
                {head}
              </span>
              {tail ? <> <span className="whitespace-nowrap">{tail}</span></> : null}
            </span>
          </p>
          <p className="relative mt-[1.2em] flex items-baseline justify-center gap-[0.75em]">
            <span className="relative">
              <GlintStar tone="gold" className="bottom-[0.15em] -left-[2em] size-[1.75em]" delay={0} />
              <GlintStar tone="dark" className="-top-[0.75em] left-1/3 size-[0.75em]" delay={0.6} />
              <GlintStar tone="gold" className="-top-[0.5em] -right-[3.5em] size-[2.25em]" delay={0.9} />
              <span aria-hidden className="bg-linear-to-b from-cta to-[color-mix(in_srgb,var(--accent)_55%,black)] bg-clip-text pb-1 font-serif text-[9.6em] leading-none font-black text-transparent tabular-nums drop-shadow-sm [@container(orientation:landscape)]:text-[7em]">
                {speed}
              </span>
              <span
                aria-hidden
                className="absolute inset-0 animate-shine-text bg-[linear-gradient(110deg,transparent_36%,var(--surface)_50%,transparent_64%)] bg-size-[250%_100%] bg-clip-text pb-1 font-serif text-[9.6em] leading-none font-black text-transparent tabular-nums motion-reduce:hidden [@container(orientation:landscape)]:text-[7em]"
              >
                {speed}
              </span>
              <span className="sr-only">{item.speed_kmh}</span>
            </span>
            <span className="text-[2.2em] font-semibold text-muted [@container(orientation:landscape)]:text-[2em]">km/h</span>
          </p>
          {showDelta ? (
            <p className="relative mt-[1.08em] inline-flex max-w-full items-center gap-[0.45em] rounded-full border-[1.5px] border-cta bg-surface px-[1.1em] py-[0.45em] text-[1.11em] font-semibold text-accent-fg [&_svg]:size-[0.9em] [&_svg]:shrink-0">
              <TrendIcon />
              <span className="text-balance">{deltaOf(item)}</span>
            </p>
          ) : null}
        </div>

        {/* Ba khối chia đều khoảng trống còn lại */}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col justify-evenly gap-[0.75em] overflow-hidden px-[1.8em] py-[1.2em]">
          <div className="flex items-center gap-[1.25em]">
            <div className="relative shrink-0 pt-[0.75em]">
              {item.is_current ? <CrownIcon className="absolute top-0 left-[1.5em] z-10 size-[2.25em] -rotate-12 fill-cta text-cta-fg/60" /> : null}
              <div className="rounded-full bg-cta p-[0.375em] shadow-card">
                <Avatar url={item.avatar_url} name={item.display_name} size={88} className="size-[2.38em]! text-[2.31em]!" />
              </div>
            </div>
            <div className="min-w-0 flex-1">
              <p className={cn("line-clamp-2 leading-tight font-bold break-words", item.display_name.length > 24 ? "text-[1.5em]" : "text-[1.86em]")}>{item.display_name}</p>
              {item.nickname || item.is_me ? (
                <p className="mt-[0.25em] flex items-center gap-[0.5em]">
                  {item.nickname ? <span className="truncate font-semibold text-accent-fg">“{item.nickname}”</span> : null}
                  {item.is_me ? <span className="shrink-0 rounded-full bg-primary-softer px-[0.75em] font-semibold text-primary">Bạn</span> : null}
                </p>
              ) : null}
              <p className="mt-[0.1em] text-[1.125em] text-muted">{item.tier ? `Hội viên · Trình độ ${item.tier}` : "Hội viên"}</p>
            </div>
          </div>

          {stats ? (
            <div className="flex items-center gap-[1.25em] rounded-2xl bg-primary-softer px-[1.25em] py-[0.9em]">
              <WinRing rate={Math.round((stats.wins / stats.matches) * 100)} className="size-[4.2em]" textClass="text-[1em]" />
              <div className="min-w-0">
                <p className="text-muted">Tỷ lệ thắng trong Lịch sử chơi</p>
                <p className="text-[1.44em] font-bold tabular-nums">
                  <span className="text-primary">{stats.wins} thắng</span> / {stats.matches} trận
                </p>
              </div>
            </div>
          ) : null}

          <div className="grid grid-cols-2 gap-[0.75em]">
            {item.racket ? (
              <div className="col-span-2">
                <TvTile icon={<RacketIcon />} label="Vợt phá kỷ lục" gold>
                  {item.racket}
                </TvTile>
              </div>
            ) : null}
            {item.resource_name ? (
              <TvTile icon={<PinIcon />} label="Sân">
                {item.resource_name}
              </TvTile>
            ) : null}
            <div className={item.resource_name ? undefined : "col-span-2"}>
              <TvTile icon={<CalendarIcon />} label="Thời điểm">
                <span className="tabular-nums">{when(item.measured_at)}</span>
              </TvTile>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

/** Ô Vợt / Sân / Thời điểm cho TvRecordPanel; chữ dài tối đa 2 hàng. */
function TvTile({ icon, label, gold = false, children }: { icon: React.ReactNode; label: string; gold?: boolean; children: React.ReactNode }) {
  return (
    <div className={cn("h-full min-w-0 rounded-2xl px-[1.25em] py-[0.8em]", gold ? "bg-accent-soft" : "bg-primary-softer")}>
      <p className={cn("flex items-center gap-[0.5em] [&_svg]:size-[1em]", gold ? "font-semibold text-accent-fg" : "text-muted")}>
        {icon}
        {label}
      </p>
      <p className="mt-[0.2em] line-clamp-2 text-[1.38em] font-bold break-words [@container(orientation:landscape)]:text-[1.2em]">{children}</p>
    </div>
  );
}

/** Ô Vợt / Sân / Thời điểm cỡ lớn cho RecordPanel. */
function PanelTile({ icon, label, gold = false, children }: { icon: React.ReactNode; label: string; gold?: boolean; children: React.ReactNode }) {
  return (
    <div className={cn("min-w-0 rounded-2xl px-5 py-[1.4vh] max-sm:portrait:rounded-xl max-sm:portrait:px-3 max-sm:portrait:py-1 [@media(max-height:31.25rem)_and_(orientation:landscape)]:rounded-lg [@media(max-height:31.25rem)_and_(orientation:landscape)]:px-2.5 [@media(max-height:31.25rem)_and_(orientation:landscape)]:py-1", gold ? "bg-accent-soft" : "bg-primary-softer")}>
      <p className={cn("flex items-center gap-2 text-base max-sm:portrait:gap-1.5 max-sm:portrait:text-xs [@media(max-height:31.25rem)_and_(orientation:landscape)]:gap-1 [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-xs", gold ? "font-semibold text-accent-fg" : "text-muted")}>
        {icon}
        {label}
      </p>
      <p className="mt-1 text-[clamp(1.125rem,2.3vh,1.6rem)] font-bold break-words max-sm:portrait:mt-0.5 max-sm:portrait:text-sm [@media(max-height:31.25rem)_and_(orientation:landscape)]:mt-0 [@media(max-height:31.25rem)_and_(orientation:landscape)]:text-sm">{children}</p>
    </div>
  );
}
