"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { STATUS_LABEL } from "@/components/booking-engine/ui";
import type { PaymentStatus } from "@/components/booking-engine/types";
import { Badge } from "@/components/ui/badge";
import { DateRange, type DateRangeValue } from "@/components/ui/date-range";
import { SearchIcon } from "@/components/ui/icons";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/cn";
import { addDaysIso, formatDayMonthYear, formatNumber, todayVn } from "@/lib/format";
import { SECTION, SECTION_TITLE } from "./court-overview";
import { t5 } from "./court-form-logic";

// Lịch đặt của sân trong ngăn chi tiết (người dùng 15/12): Sắp tới / Đã qua, tìm theo tên / SĐT / mã, lọc trạng thái tiền
// hoặc chỉ sự kiện, lọc khoảng ngày chơi; danh sách cuộn trong khung, kéo tới cuối thì tải thêm (API /resources/{code}/slots).

type Slot = components["schemas"]["UpcomingOut"];
type When = "upcoming" | "past";
type Filter = "all" | "unpaid" | "paid" | "uncollectible" | "session";

const PAGE = 20;
const WHENS: { key: When; label: string }[] = [
  { key: "upcoming", label: "Sắp tới" },
  { key: "past", label: "Đã qua" },
];
const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "Tất cả" },
  { key: "unpaid", label: "Chưa thanh toán" },
  { key: "paid", label: "Đã thanh toán" },
  { key: "uncollectible", label: "Không thu được" },
  { key: "session", label: "Sự kiện" },
];
const NO_RANGE: DateRangeValue = { from: "", to: "" };
const LINK = "inline-flex min-h-11 items-center self-start text-sm font-semibold text-primary hover:underline focus-ring sm:min-h-0";

export function CourtSlots({ code, firstUpcoming }: { code: string; firstUpcoming?: string }) {
  const [when, setWhen] = useState<When>("upcoming");
  const [filter, setFilter] = useState<Filter>("all");
  const [draft, setDraft] = useState("");
  const [q, setQ] = useState("");
  const [range, setRange] = useState<DateRangeValue>(NO_RANGE);
  // items null = đang tải trang đầu; error = lỗi lần tải gần nhất
  const [items, setItems] = useState<Slot[] | null>(null);
  const [total, setTotal] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const seq = useRef(0);
  const box = useRef<HTMLDivElement>(null);
  const sentinel = useRef<HTMLLIElement>(null);
  const today = todayVn();

  // Gõ tìm: chờ 300 ms rồi mới gọi API
  useEffect(() => {
    const t = setTimeout(() => setQ(draft.trim()), 300);
    return () => clearTimeout(t);
  }, [draft]);

  const query = (offset: number) => ({
    when,
    limit: PAGE,
    offset,
    ...(q ? { q } : {}),
    ...(filter !== "all" ? { status: filter } : {}),
    ...(range.from && range.to ? { date_from: range.from, date_to: range.to } : {}),
  });

  // Đổi tab / bộ lọc ⇒ tải lại trang đầu, cuộn khung về đầu
  useEffect(() => {
    const mine = ++seq.current;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- tải lại khi đổi bộ lọc
    setItems(null);
    setError(false);
    // Lượt "Xem thêm" của bộ lọc cũ (nếu đang chạy) bị bỏ qua ⇒ mở khóa nút cho bộ lọc mới
    setLoadingMore(false);
    box.current?.scrollTo({ top: 0 });
    api
      .GET("/api/v1/booking/resources/{code}/slots", { params: { path: { code }, query: query(0) } })
      .then(({ data }) => {
        if (mine !== seq.current) return;
        if (data) {
          setItems(data.items);
          setTotal(data.total);
        } else setError(true);
      })
      .catch(() => mine === seq.current && setError(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- query() đọc đúng các giá trị dưới đây
  }, [code, when, filter, q, range, attempt]);

  const hasMore = items !== null && items.length < total;

  const loadMore = () => {
    if (!items || loadingMore || !hasMore) return;
    const mine = seq.current;
    setLoadingMore(true);
    api
      .GET("/api/v1/booking/resources/{code}/slots", { params: { path: { code }, query: query(items.length) } })
      .then(({ data }) => {
        if (mine !== seq.current || !data) return;
        setItems((prev) => [...(prev ?? []), ...data.items]);
        setTotal(data.total);
      })
      .catch(() => undefined)
      .finally(() => mine === seq.current && setLoadingMore(false));
  };

  // Kéo tới cuối khung ⇒ tải thêm
  const more = useRef(loadMore);
  useEffect(() => {
    more.current = loadMore;
  });
  useEffect(() => {
    const el = sentinel.current;
    if (!el || !hasMore) return;
    const io = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && more.current(), { root: box.current, rootMargin: "120px" });
    io.observe(el);
    return () => io.disconnect();
  }, [hasMore, items]);

  const filtered = Boolean(q || filter !== "all" || (range.from && range.to));

  return (
    <section aria-labelledby="court-slots" className={SECTION}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="court-slots" className={SECTION_TITLE}>Lịch đặt của sân</h3>
        <div role="group" aria-label="Sắp tới hoặc đã qua" className="grid grid-cols-2 gap-1 rounded-lg bg-background p-1">
          {WHENS.map((w) => (
            <button
              key={w.key}
              type="button"
              aria-pressed={when === w.key}
              onClick={() => setWhen(w.key)}
              className={cn("h-11 rounded-md px-3 text-sm font-semibold transition-colors focus-ring sm:h-8", when === w.key ? "bg-surface text-primary-hover shadow-card" : "text-muted")}
            >
              {w.label}
            </button>
          ))}
        </div>
      </div>

      <Input
        compact
        type="search"
        aria-label="Tìm lịch đặt của sân"
        placeholder="Tìm tên khách, SĐT, mã đơn, sự kiện…"
        value={draft}
        maxLength={60}
        onChange={(e) => setDraft(e.target.value)}
        onClear={() => setDraft("")}
        clearLabel="Xóa chữ tìm"
        startSlot={<SearchIcon className="size-4" />}
      />

      <div role="group" aria-label="Lọc theo trạng thái" className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-0.5">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            type="button"
            aria-pressed={filter === f.key}
            onClick={() => setFilter(f.key)}
            className={cn(
              "h-9 shrink-0 rounded-full border px-3 text-xs font-medium whitespace-nowrap transition-colors focus-ring sm:h-8",
              filter === f.key ? "border-primary bg-primary text-surface" : "border-border-strong hover:bg-primary-softer",
            )}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="flex flex-wrap items-end gap-2">
        <DateRange
          from={range.from}
          to={range.to}
          min={when === "upcoming" ? today : undefined}
          max={when === "past" ? today : addDaysIso(today, 730)}
          onChange={(next) => setRange(next.from <= next.to ? next : { from: next.to, to: next.from })}
          inputWidth="w-36"
          t={{ from: "Từ ngày", to: "Đến ngày" }}
        />
        {range.from || range.to ? (
          <button type="button" onClick={() => setRange(NO_RANGE)} className="min-h-11 text-sm font-semibold text-primary hover:underline focus-ring sm:min-h-9">
            Bỏ lọc ngày
          </button>
        ) : null}
      </div>

      {items === null && !error ? (
        <Skeleton className="h-40 w-full" />
      ) : error && items === null ? (
        <p className="flex flex-wrap items-center gap-2 text-sm text-danger">
          Không tải được lịch đặt.
          <button type="button" onClick={() => setAttempt((n) => n + 1)} className="min-h-11 font-semibold underline focus-ring sm:min-h-0">
            Thử lại
          </button>
        </p>
      ) : items && items.length === 0 ? (
        <p className="text-sm text-muted">
          {filtered ? "Không có lịch nào khớp bộ lọc." : when === "upcoming" ? "Chưa có lịch đặt sắp tới." : "Chưa có lịch đặt nào đã qua."}
        </p>
      ) : items ? (
        <>
          <p className="text-ui text-muted" aria-live="polite">
            {formatNumber(total)} lịch · {when === "upcoming" ? "sớm nhất trước" : "mới nhất trước"}
          </p>
          {/* Khung cuộn riêng: danh sách dài không đẩy phần Thống kê xuống quá xa */}
          <div ref={box} className="max-h-[min(26rem,50vh)] overflow-y-auto overscroll-contain rounded-lg border border-border/60 px-3">
            <ul className="flex flex-col divide-y divide-border/60">
              {items.map((u) => (
                <li key={`${u.code}-${u.play_date}-${u.start_time}`} className="flex items-start justify-between gap-3 py-2.5">
                  <span className="flex min-w-0 flex-col">
                    <span className="text-sm font-semibold tabular-nums">
                      {formatDayMonthYear(u.play_date)} · {t5(u.start_time)}–{t5(u.end_time)}
                    </span>
                    <span className="text-ui text-muted wrap-anywhere">
                      {u.kind === "session" ? `Sự kiện · ${u.title}` : u.title} · <span className="tabular-nums">{u.code}</span>
                    </span>
                  </span>
                  {u.payment_status ? (
                    <Badge variant={u.payment_status === "paid" ? "success" : u.payment_status === "unpaid" ? "warning" : "neutral"}>
                      {STATUS_LABEL[u.payment_status as PaymentStatus] ?? u.payment_status}
                    </Badge>
                  ) : null}
                </li>
              ))}
              {hasMore ? (
                <li ref={sentinel} className="py-2.5 text-center">
                  <button type="button" onClick={loadMore} disabled={loadingMore} className="min-h-11 text-sm font-semibold text-primary hover:underline focus-ring disabled:opacity-60 sm:min-h-8">
                    {loadingMore ? "Đang tải…" : `Xem thêm (${formatNumber(total - items.length)})`}
                  </button>
                </li>
              ) : null}
            </ul>
          </div>
        </>
      ) : null}

      <Link href={firstUpcoming ? `/admin/dat-san?date=${firstUpcoming}` : "/admin/dat-san"} className={LINK}>
        Xem trên lịch ›
      </Link>
    </section>
  );
}
