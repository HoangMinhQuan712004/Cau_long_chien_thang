"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { errorText } from "@/lib/api/write";
import { cn } from "@/lib/cn";
import { formatDayMonthYear, formatNumber, todayVn } from "@/lib/format";
import { ClipPlayer } from "./clip-player";
import { type CourtVideo, getCourtVideos, getVideoDay, type VideoDay, type VideoKind } from "./requests";
import { clockAt, slotRange } from "./timeline";

// Xem lại video của sân: chọn loại (trận đấu / cú đập nhanh), ngày, sân, khung 30 phút. Dùng chung cho khu hội viên và quản trị.
// Trận đấu: các clip một phút của khung phát nối tiếp. Cú đập: từng clip ±10 giây, mới nhất trước.

const KINDS: { key: VideoKind; label: string }[] = [
  { key: "play", label: "Trận đấu" },
  { key: "speed", label: "Cú đập nhanh" },
];
const ALL_DAY = "";

const chip = (on: boolean) =>
  cn(
    "inline-flex h-11 shrink-0 items-center gap-1.5 rounded-full border px-4 text-sm font-semibold whitespace-nowrap tabular-nums focus-ring sm:h-9",
    on ? "border-primary-hover bg-primary-hover text-surface" : "border-border-strong bg-surface hover:bg-primary-softer",
  );

type Choice = { court: string; slot: string };
type List = { key: string; items: CourtVideo[] };

/** Sân đang chọn nếu còn video loại này, không thì sân đầu tiên có; khung đang chọn nếu còn, không thì khung mới nhất / cả ngày. */
function settle(day: VideoDay, kind: VideoKind, want: Choice): Choice | null {
  const courts = day.courts.filter((c) => c[kind].length > 0);
  const court = courts.find((c) => c.court_code === want.court) ?? courts[0];
  if (!court) return null;
  const slots = court[kind];
  if (slots.some((s) => s.slot === want.slot)) return { court: court.court_code, slot: want.slot };
  return { court: court.court_code, slot: kind === "speed" ? ALL_DAY : slots[slots.length - 1].slot };
}

export function CourtVideos() {
  const [kind, setKind] = useState<VideoKind>("play");
  const [today, setToday] = useState("");
  const [day, setDay] = useState<VideoDay | null>(null);
  const [want, setWant] = useState<Choice>({ court: "", slot: ALL_DAY });
  const [list, setList] = useState<List | null>(null);
  const [picked, setPicked] = useState({ index: 0, start: 0, touched: false });
  const [error, setError] = useState("");
  const daySeq = useRef(0);
  const listSeq = useRef(0);
  const stage = useRef<HTMLDivElement>(null);
  const slotRow = useRef<HTMLDivElement>(null);

  const loadDay = useCallback(async (date: string, orLatest = false) => {
    const n = ++daySeq.current;
    setError("");
    let res = await getVideoDay(date);
    // Mở màn mà hôm nay chưa có video: sang ngày gần nhất có
    if (orLatest && res.ok && res.data.courts.length === 0 && res.data.last_day && res.data.last_day !== date) res = await getVideoDay(res.data.last_day);
    if (n !== daySeq.current) return; // chỉ nhận kết quả của lần gọi mới nhất
    if (res.ok) setDay(res.data);
    else setError(errorText(res.error));
  }, []);

  useEffect(() => {
    const date = todayVn();
    // eslint-disable-next-line react-hooks/set-state-in-effect -- giờ hiện tại chỉ đọc ở trình duyệt
    setToday(date);
    void loadDay(date, true);
  }, [loadDay]);

  const choice = day ? settle(day, kind, want) : null;
  const { court, slot } = choice ?? { court: "", slot: ALL_DAY };
  const date = day?.day ?? "";
  const listKey = choice ? `${kind}|${date}|${court}|${slot}` : "";

  const loadList = useCallback(async (key: string) => {
    const n = ++listSeq.current;
    const [k, d, c, s] = key.split("|");
    setError("");
    const res = await getCourtVideos({ kind: k as VideoKind, court: c, date: d, ...(s ? { slot: s } : {}) });
    if (n !== listSeq.current) return;
    if (res.ok) {
      setPicked({ index: 0, start: 0, touched: false });
      setList({ key, items: res.data.items });
    } else setError(errorText(res.error));
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- tải lại khi đổi bộ lọc
    if (listKey) void loadList(listKey);
  }, [loadList, listKey]);

  // Điện thoại: hàng khung giờ cuộn ngang ⇒ đưa khung đang chọn vào giữa (chỉ cuộn hàng này, không cuộn trang)
  useEffect(() => {
    const row = slotRow.current;
    const on = row?.querySelector<HTMLElement>("[aria-pressed=true]");
    if (row && on) row.scrollLeft = on.offsetLeft - row.offsetLeft - (row.clientWidth - on.clientWidth) / 2;
  }, [listKey]);

  const items = list?.key === listKey ? list.items : null;
  const courts = day?.courts.filter((c) => c[kind].length > 0) ?? [];
  const current = courts.find((c) => c.court_code === court);
  const slots = current?.[kind] ?? [];
  const index = items ? Math.min(picked.index, items.length - 1) : 0;
  const video = items?.[index];
  const place = current ? `${current.court_name}, ${slot ? slotRange(slot) : "cả ngày"}` : "";

  function pick(i: number) {
    setPicked((p) => ({ index: i, start: p.start + 1, touched: true }));
    if (window.matchMedia("(max-width: 1023px)").matches) {
      const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      stage.current?.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
    }
  }

  return (
    <div className="space-y-4">
      <section aria-label="Bộ lọc" className="space-y-3 rounded-2xl bg-surface p-4 shadow-card">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
          <div role="group" aria-label="Loại video" className="flex gap-1 rounded-full bg-background p-1">
            {KINDS.map((k) => (
              <button
                key={k.key}
                type="button"
                aria-pressed={kind === k.key}
                onClick={() => setKind(k.key)}
                className={cn("h-11 rounded-full px-4 text-sm font-semibold whitespace-nowrap focus-ring sm:h-9", kind === k.key ? "bg-primary-hover text-surface" : "text-muted hover:text-primary")}
              >
                {k.label}
              </button>
            ))}
          </div>
          {day && today ? (
            <DatePicker
              value={date}
              today={today}
              min={day.first_day ?? undefined}
              max={day.last_day ?? undefined}
              onChange={(d) => void loadDay(d)}
              field={{ label: "Ngày", className: "min-w-36" }}
            />
          ) : (
            <Skeleton className="h-9 w-36" />
          )}
        </div>
        {courts.length > 0 ? (
          <>
            <div role="group" aria-label="Sân" className="flex scrollbar-none gap-2 overflow-x-auto p-0.5">
              {courts.map((c) => (
                <button key={c.court_code} type="button" aria-pressed={c.court_code === court} onClick={() => setWant({ court: c.court_code, slot })} className={chip(c.court_code === court)}>
                  {c.court_name}
                </button>
              ))}
            </div>
            <div ref={slotRow} role="group" aria-label="Khung giờ 30 phút" className="flex scrollbar-none gap-2 overflow-x-auto p-0.5 sm:flex-wrap">
              {kind === "speed" ? (
                <button type="button" aria-pressed={slot === ALL_DAY} onClick={() => setWant({ court, slot: ALL_DAY })} className={chip(slot === ALL_DAY)}>
                  Cả ngày
                </button>
              ) : null}
              {slots.map((s) => (
                <button key={s.slot} type="button" aria-pressed={s.slot === slot} aria-label={`${slotRange(s.slot)}, ${s.count} clip`} onClick={() => setWant({ court, slot: s.slot })} className={chip(s.slot === slot)}>
                  {s.slot}
                  {kind === "speed" ? <span className="opacity-75">{s.count}</span> : null}
                </button>
              ))}
            </div>
          </>
        ) : null}
      </section>

      {error ? (
        <section role="alert" className="flex flex-col items-center gap-3 rounded-2xl bg-surface px-6 py-10 text-center text-sm shadow-card">
          <p className="text-danger">{error}</p>
          <Button variant="secondary" onClick={() => void (listKey ? loadList(listKey) : loadDay(date || today, !date))}>
            Thử lại
          </Button>
        </section>
      ) : !day || (choice && !items) ? (
        <div aria-busy className="grid gap-4 lg:grid-cols-[minmax(0,1.9fr)_minmax(0,1fr)]">
          <p role="status" className="sr-only">
            Đang tải…
          </p>
          <Skeleton className="aspect-video w-full rounded-2xl" />
          <Skeleton className="h-64 w-full rounded-2xl" />
        </div>
      ) : !video || !items ? (
        <section className="rounded-2xl bg-surface py-8 shadow-card">
          <EmptyState
            title={`Chưa có video ${kind === "play" ? "trận đấu" : "cú đập nhanh"} ngày ${formatDayMonthYear(date)}`}
            description={kind === "play" ? "Camera ở sân tự quay trong giờ mở cửa, video hiện ở đây sau vài phút." : "Mỗi cú đập nhanh được cắt thành một clip ngắn và hiện ở đây sau chưa đầy một phút."}
          />
        </section>
      ) : (
        <div ref={stage} className="grid scroll-mt-20 gap-4 lg:grid-cols-[minmax(0,1.9fr)_minmax(0,1fr)]">
          <div className="min-w-0">
            {kind === "play" ? (
              <ClipPlayer key={`${listKey}|${picked.start}`} clips={items} index={index} onIndex={(i) => setPicked((p) => ({ ...p, index: i }))} title={place} autoPlay={picked.touched} />
            ) : (
              <ClipPlayer key={`${video.id}|${picked.start}`} clips={[video]} index={0} onIndex={() => undefined} title={`${formatNumber(video.speed_kmh ?? 0)} km/h, ${place}`} badge={`${formatNumber(video.speed_kmh ?? 0)} km/h`} autoPlay={picked.touched} />
            )}
          </div>
          <section aria-label="Danh sách clip" className="flex min-w-0 flex-col rounded-2xl bg-surface p-3 shadow-card lg:relative">
            <h2 className="px-2 pb-2 text-sm font-bold">
              {place} <span className="font-normal text-muted">· {items.length} clip</span>
            </h2>
            {/* Máy tính: danh sách cao bằng trình phát, cuộn bên trong */}
            <ul className="max-h-96 space-y-0.5 overflow-y-auto lg:absolute lg:inset-x-3 lg:top-11 lg:bottom-3 lg:max-h-none">
              {items.map((v, i) => (
                <li key={v.id}>
                  <button
                    type="button"
                    aria-current={i === index ? "true" : undefined}
                    onClick={() => pick(i)}
                    className={cn("flex min-h-11 w-full items-center gap-3 rounded-xl px-3 text-left text-sm tabular-nums focus-ring-inset", i === index ? "bg-primary-soft font-semibold text-primary" : "hover:bg-primary-softer")}
                  >
                    {v.speed_kmh != null ? (
                      <>
                        <b className="text-base">{formatNumber(v.speed_kmh)} km/h</b>
                        <span className="ml-auto text-muted">{clockAt(v, v.impact_offset_s ?? 0)}</span>
                      </>
                    ) : (
                      <>
                        <span>{clockAt(v)}</span>
                        <span className="ml-auto text-muted">{Math.round(v.duration_s)} giây</span>
                      </>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}
    </div>
  );
}
