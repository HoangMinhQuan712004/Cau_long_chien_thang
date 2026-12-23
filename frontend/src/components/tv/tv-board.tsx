import { Avatar } from "@/components/member-area/avatar";
import { CrownIcon } from "@/components/member-area/record-card";
import type { RecordBreakItem } from "@/components/records/requests";
import { cn } from "@/lib/cn";
import { formatDayMonthYear, vnDate } from "@/lib/format";

// Bảng "Kỷ lục cú đập" trên màn chờ của /tv: các lần phá kỷ lục, mới nhất trước (= nhanh nhất trước), dòng đầu là kỷ lục hiện tại.
// Đọc từ xa ⇒ cỡ chữ theo bề cao màn hình (nhỏ nhất 2,2vh); tối đa 8 dòng vừa một màn, không cuộn.
// Màn dọc hẹp: cỡ chữ theo bề ngang. Phông không có chữ số đều nhau ⇒ hai cột số đặt bề rộng tối thiểu cho thẳng hàng.
// Tên / ảnh ẩn danh do server quyết định (T-030).

export function TvBoard({ items }: { items: RecordBreakItem[] }) {
  return (
    <section aria-label="Kỷ lục cú đập" className="flex w-full min-w-0 flex-col landscape:flex-1">
      <h2 className="flex items-center gap-[1.2vh] text-[min(3.6vh,5vw)] font-extrabold text-cta">
        <CrownIcon className="size-[1.2em]" />
        Kỷ lục cú đập
      </h2>
      <ol className="mt-[1.6vh] flex flex-col gap-[1vh]">
        {items.map((r, i) => (
          <Row key={r.id} item={r} rank={i + 1} />
        ))}
      </ol>
    </section>
  );
}

function Row({ item, rank }: { item: RecordBreakItem; rank: number }) {
  const top = rank === 1;
  const small = "text-[min(2.2vh,2.9vw)]";
  return (
    <li className={cn("flex h-[9.4vh] items-center gap-[1.4vw] rounded-[1.6vh] px-[1.4vw] portrait:h-[6.6vh]", top ? "bg-cta text-cta-fg" : "bg-surface/8")}>
      <b className="w-[1.4em] shrink-0 text-center text-[min(3.2vh,4vw)] tabular-nums">{rank}</b>
      <Avatar url={item.avatar_url} name={item.display_name} size={48} className={cn("size-[6.4vh]! text-[2.8vh]! portrait:size-[4.6vh]! portrait:text-[2vh]!", top && "ring-[0.4vh] ring-surface")} />
      <div className="min-w-0 flex-1 leading-tight">
        <p className="truncate text-[min(3vh,3.8vw)] font-bold">{item.display_name}</p>
        <p className={cn("truncate", small, top ? "font-semibold" : "text-surface/75")}>
          {/* Màn dọc không đủ bề ngang cho cả nhãn lẫn ngày: nền vàng đã nói đây là kỷ lục hiện tại */}
          {top ? <span className="portrait:hidden">Kỷ lục hiện tại · </span> : null}
          {[item.resource_name, formatDayMonthYear(vnDate(item.measured_at))].filter(Boolean).join(" · ")}
        </p>
      </div>
      <p className={cn("min-w-[5em] shrink-0 text-right font-semibold tabular-nums", small, top ? "" : "text-cta")}>{item.delta_kmh === null ? "Mốc đầu" : `+${item.delta_kmh} km/h`}</p>
      <p className="shrink-0 text-right font-black whitespace-nowrap tabular-nums">
        <span className="inline-block min-w-[2.2em] text-[min(5vh,6.4vw)] leading-none">{item.speed_kmh}</span> <span className={cn("font-semibold", small)}>km/h</span>
      </p>
    </li>
  );
}
