"use client";

import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { LiveRecordTakeover } from "@/components/member-area/live-record-takeover";
import { type Period, PeriodStepper, PeriodTabs, PERIODS, periodPhrase, rankLabel } from "@/components/member-area/period-nav";
import { PageBanner } from "@/components/member-area/page-banner";
import { Podium } from "@/components/member-area/ranking-parts";
import { RankRows } from "@/components/member-area/ranking-table";
import { getTvRanking, TV_BAD_CODE } from "@/components/records/requests";
import { SiteLogo } from "@/components/site-logo";
import { TvClip } from "@/components/tv/tv-clip";
import type { components } from "@/lib/api/schema";
import { vnDate } from "@/lib/format";
import { tvLive, useLiveRecords } from "@/lib/live-records";
import type { RowClip } from "@/lib/ranking-card";
import { cheerReducer, initialCheer } from "@/lib/tv";

// Bảng xếp hạng trên TV: một cột như trang Bảng xếp hạng của hội viên (banner + bục, bảng hạng 4–10 ở dưới), không "Hạng của
// tôi". Người có video thì bấm (chuột, cảm ứng, điều khiển) mở popup to tự phát. Vừa đúng một màn hình: cỡ chữ gốc theo khổ
// màn ở globals.css (`data-tv-board`). Tuần / Tháng / Năm và kỳ trước / sau bấm được bằng chuột hoặc điều khiển; kỳ chọn được nhớ trên TV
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
  // Nhãn "Hạng n <kỳ>" chốt lúc mở: bảng tải lại (hay tự về kỳ hiện tại) không đổi popup đang xem
  const openClip = useCallback((c: RowClip) => data && dispatch({ type: "play", clip: { ...c, label: rankLabel(c.rank, data) } }), [data]);
  const closeClip = useCallback(() => dispatch({ type: "closeClip" }), []);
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
      <div data-tv-board={cheer.record ? undefined : ""} inert={cheer.record !== null} onClickCapture={() => setTouches((n) => n + 1)} onKeyDownCapture={() => setTouches((n) => n + 1)} className="absolute inset-0 flex flex-col overflow-hidden bg-background text-foreground">
        <div className="shrink-0">
          <PageBanner
            compact
            mobileTitle
            title={
              <span className="flex items-center gap-3">
                <SiteLogo url={logoUrl} className="size-10 [&_svg]:size-3/5" />
                Bảng xếp hạng
              </span>
            }
            // Một hàng, rộng tối đa 40rem: tên sân dài mà đẩy cụm Tuần / Tháng / Năm xuống hàng thì dòng 10 ra khỏi màn
            subtitle={<span className="block max-w-[40rem] truncate">{`${name} · Top 10 cú đập nhanh nhất${data ? ` · ${periodPhrase(data)}` : ""}`}</span>}
            aside={
              <div className="flex flex-wrap items-center gap-2">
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
            }
          >
            {!data ? (
              <p className="py-10 text-center text-surface/80" aria-busy>
                Đang tải…
              </p>
            ) : top3.length === 0 ? (
              <p className="px-6 py-10 text-center text-3xl font-bold text-balance">Chưa có cú đập nào trong {empty}</p>
            ) : (
              <Podium key={runKey} top3={top3} onPlay={openClip} kiosk />
            )}
          </PageBanner>
        </div>
        {data && rest.length > 0 ? (
          <div className="mx-auto min-h-0 w-full max-w-6xl flex-1 overflow-hidden px-4 py-3">
            <RankRows key={`rows-${runKey}`} rows={rest} best={data.top[0].speed_kmh} floor={data.bar_floor_kmh} onPlay={openClip} kiosk />
          </div>
        ) : null}
      </div>
      {cheer.clip ? <TvClip clip={cheer.clip} onClose={closeClip} /> : null}
      {cheer.record ? <LiveRecordTakeover key={cheer.record.record_id} record={cheer.record} onClose={closeCheer} unattended={{ code }} /> : null}
    </>
  );
}
