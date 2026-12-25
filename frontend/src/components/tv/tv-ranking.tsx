"use client";

import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { LiveRecordTakeover } from "@/components/member-area/live-record-takeover";
import { type Period, PeriodStepper, PeriodTabs, PERIODS, periodPhrase } from "@/components/member-area/period-nav";
import { Podium } from "@/components/member-area/ranking-parts";
import { RankRows } from "@/components/member-area/ranking-table";
import { getTvRanking, TV_BAD_CODE } from "@/components/records/requests";
import { NetMesh } from "@/components/net-mesh";
import { SiteLogo } from "@/components/site-logo";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/cn";
import { vnDate } from "@/lib/format";
import { tvLive, useLiveRecords } from "@/lib/live-records";
import { cheerReducer, initialCheer } from "@/lib/tv";

// Bảng xếp hạng trên TV: cùng bục và bảng hạng 4–10 của khu hội viên, không bấm được dòng nào, không "Hạng của tôi".
// Vừa đúng một màn hình: cỡ chữ gốc theo khổ màn ở globals.css (`data-tv-board`), màn ngang bục bên trái – bảng bên phải,
// màn dọc trên – dưới. Tuần / Tháng / Năm và kỳ trước / sau bấm được bằng chuột hoặc điều khiển; kỳ chọn được nhớ trên TV
// đó (mặc định Tháng). Đang xem kỳ cũ mà IDLE_BACK_MS không ai bấm thì về kỳ hiện tại.

const POLL_MS = 30_000;
const FIRST_LOAD_RETRY_MS = 10_000;
const IDLE_BACK_MS = 10 * 60_000;
const PERIOD_KEY = "tv-period";

type Ranking = components["schemas"]["SpeedRanking"];

// TV có thể chặn localStorage (chế độ riêng tư, trình duyệt tivi): khi đó chỉ không nhớ được
function savedPeriod(): Period {
  try {
    const saved = window.localStorage.getItem(PERIOD_KEY);
    return PERIODS.find((p) => p.key === saved)?.key ?? "month";
  } catch {
    return "month";
  }
}

function savePeriod(period: Period) {
  try {
    window.localStorage.setItem(PERIOD_KEY, period);
  } catch {
    // không nhớ được thì thôi
  }
}

export function TvRanking({ name, logoUrl, code, onDenied }: { name: string; logoUrl: string | null; code: string; onDenied: () => void }) {
  const [period, setPeriod] = useState<Period>(savedPeriod);
  const [anchor, setAnchor] = useState<string | undefined>(undefined); // một ngày trong kỳ đang xem; undefined = kỳ hiện tại
  const [touches, setTouches] = useState(0);
  const [data, setData] = useState<Ranking | null>(null);
  const [nowMs, setNowMs] = useState(0);
  const [cheer, dispatch] = useReducer(cheerReducer, initialCheer);
  const closeCheer = useCallback(() => dispatch({ type: "close" }), []);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const n = ++seq.current;
    const res = await getTvRanking(code, period, anchor);
    if (!res.ok && res.error.code === TV_BAD_CODE) onDenied(); // đổi mã lúc TV đang chạy: ngừng luôn
    if (res.ok && n === seq.current) {
      setData(res.data); // lỗi: giữ bảng đang có
      setNowMs(Date.now());
    }
    return res.ok;
  }, [code, period, anchor, onDenied]);

  useEffect(() => {
    let off = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let loaded = false;
    const poll = async () => {
      loaded = (await load()) || loaded;
      if (!off) timer = setTimeout(poll, loaded ? POLL_MS : FIRST_LOAD_RETRY_MS);
    };
    void poll();
    return () => {
      off = true;
      clearTimeout(timer);
    };
  }, [load]);

  useEffect(() => {
    if (!anchor) return;
    const timer = setTimeout(() => setAnchor(undefined), IDLE_BACK_MS);
    return () => clearTimeout(timer);
  }, [anchor, touches]);

  useLiveRecords((e) => {
    dispatch({ type: "live", now: Date.now(), ...e });
    void load();
  }, tvLive(code));

  const top3 = (data?.top ?? []).slice(0, 3);
  const rest = (data?.top ?? []).slice(3, 10);
  const today = nowMs ? vnDate(new Date(nowMs).toISOString()) : "";
  const past = Boolean(data && today && data.end < today);
  const runKey = data ? `${data.period}-${data.start}` : "";
  const noun = PERIODS.find((x) => x.key === data?.period)?.noun;
  const empty = past && data ? periodPhrase(data) : `${noun} ${data?.period === "year" ? "nay" : "này"}`;

  return (
    <>
      {/* `data-tv-board` bỏ đi lúc chúc mừng: màn đó giữ cỡ chữ thường của TV */}
      <div data-tv-board={cheer.record ? undefined : ""} inert={cheer.record !== null} onClickCapture={() => setTouches((n) => n + 1)} onKeyDownCapture={() => setTouches((n) => n + 1)} className="absolute inset-0 flex flex-col overflow-hidden bg-background text-foreground landscape:flex-row">
        <section className={cn("relative isolate flex min-h-0 flex-col overflow-hidden bg-appbar text-surface", rest.length > 0 ? "portrait:shrink-0 landscape:w-[44%] landscape:shrink-0" : "flex-1")}>
          <NetMesh />
          <header className="relative z-10 flex flex-col items-center gap-3 px-4 pt-4 text-center">
            <p className="flex max-w-full items-center gap-3">
              <SiteLogo url={logoUrl} className="size-14 [&_svg]:size-3/5" />
              <span className="min-w-0 truncate text-2xl font-extrabold">{name}</span>
            </p>
            <h1 className="text-xl font-bold">Bảng xếp hạng · Top 10 cú đập nhanh nhất</h1>
            <div className="flex flex-wrap items-center justify-center gap-2">
              {/* Tab đang chọn theo bảng đang hiện: đổi kỳ mà chưa tải được thì không nói một kỳ, hiện kỳ khác */}
              <PeriodTabs
                period={data?.period ?? period}
                onPeriod={(p) => {
                  setPeriod(p);
                  setAnchor(undefined);
                  savePeriod(p);
                }}
              />
              {data ? (
                <PeriodStepper
                  range={data}
                  anchor={data.period === period ? anchor : undefined}
                  today={today}
                  onStep={(date) => {
                    setPeriod(data.period); // bước từ kỳ đang thấy, kể cả khi vừa bấm kỳ khác mà chưa tải được
                    setAnchor(date);
                  }}
                />
              ) : null}
            </div>
          </header>
          <div className="relative flex min-h-0 flex-1 flex-col justify-center">
            {!data ? (
              <p className="py-10 text-center text-surface/80" aria-busy>
                Đang tải…
              </p>
            ) : top3.length === 0 ? (
              <p className="px-6 py-10 text-center text-3xl font-bold text-balance">Chưa có cú đập nào trong {empty}</p>
            ) : (
              <Podium key={runKey} top3={top3} />
            )}
          </div>
        </section>
        {data && rest.length > 0 ? (
          <div className="flex min-h-0 flex-1 flex-col justify-center p-4 landscape:p-6">
            <RankRows key={`rows-${runKey}`} rows={rest} best={data.top[0].speed_kmh} floor={data.bar_floor_kmh} />
          </div>
        ) : null}
      </div>
      {cheer.record ? <LiveRecordTakeover key={cheer.record.record_id} record={cheer.record} onClose={closeCheer} unattended={{ code }} /> : null}
    </>
  );
}
