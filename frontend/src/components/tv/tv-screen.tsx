"use client";

import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { LiveRecordTakeover } from "@/components/member-area/live-record-takeover";
import { RecordPanel } from "@/components/member-area/record-card";
import { LoopPlayer } from "@/components/records/loop-player";
import { getTvRecords, type RecordBreakItem, TV_BAD_CODE } from "@/components/records/requests";
import { SiteLogo } from "@/components/site-logo";
import { cn } from "@/lib/cn";
import { type LiveEvent, type LiveRecord, tvLive, useLiveRecords } from "@/lib/live-records";
import { initialPlaylist, loopsForever, type Playlist, type PlaylistAction, playlistReducer } from "@/lib/tv-playlist";
import { TvBoard } from "./tv-board";
import { useDailyReload, useIdleCursor, useKeepAwake } from "./use-kiosk";

// /tv (người dùng 23/12): màn hình tivi ở sân, chiếu nối tiếp video các lần phá kỷ lục, cột thông tin như Video & kỷ lục.
// Không đăng nhập nhưng cần mã trong link (`?ma=`, Admin lấy ở Quản trị → Kỷ lục): thiếu / sai mã ⇒ màn báo, không gọi lại.
// Không nút: mọi thứ tự chạy, lỗi mạng không hiện lên màn. Thứ tự phát ở lib/tv-playlist.ts.
// Kỷ lục mới ⇒ màn chúc mừng như khu hội viên (LiveRecordTakeover), video nền dừng rồi chạy tiếp sau đó.

const PLAYS = 2;
const POLL_MS = 30_000;
const FIRST_LOAD_RETRY_MS = 10_000;
const REST_MS = 30_000; // mọi video đều lỗi: nghỉ rồi mới thử lại
const CLIP_WAIT_MS = 3000;

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

type Brand = { name: string; logoUrl: string | null };

export function TvScreen(brand: Brand) {
  const code = useSearchParams().get("ma")?.trim() ?? "";
  const [denied, setDenied] = useState(false);
  const deny = useCallback(() => setDenied(true), []);
  const cursorIdle = useIdleCursor();
  useKeepAwake();
  useDailyReload();
  return (
    <main data-tv className={cn("fixed inset-0 overflow-hidden bg-black", cursorIdle && "cursor-none")}>
      {code && !denied ? <TvPlaylist {...brand} code={code} onDenied={deny} /> : <TvIdle {...brand} notice="Link màn hình TV không đúng. Lấy link ở Quản trị → Kỷ lục." />}
    </main>
  );
}

function TvPlaylist({ name, logoUrl, code, onDenied }: Brand & { code: string; onDenied: () => void }) {
  const [list, dispatch] = useReducer<Playlist<RecordBreakItem>, [PlaylistAction<RecordBreakItem>]>(playlistReducer, initialPlaylist);
  const [board, setBoard] = useState<RecordBreakItem[]>(); // undefined: chưa tải được lần nào
  const [cheer, setCheer] = useState<LiveRecord | null>(null);
  const closeCheer = useCallback(() => setCheer(null), []);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const n = ++seq.current;
    const res = await getTvRecords(code);
    if (!res.ok && res.error.code === TV_BAD_CODE) onDenied(); // đổi mã lúc TV đang chạy: ngừng luôn
    if (res.ok && n === seq.current) {
      dispatch({ type: "loaded", items: res.data.items }); // lỗi: giữ danh sách đang có
      setBoard(res.data.board);
    }
    return res.ok;
  }, [code, onDenied]);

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

  const { resting } = list;
  useEffect(() => {
    if (!resting) return;
    const timer = setTimeout(() => dispatch({ type: "rested" }), REST_MS);
    return () => clearTimeout(timer);
  }, [resting]);

  const onLive = async ({ event, record }: LiveEvent) => {
    if (event === "record.new") {
      setCheer(record);
      void load();
      return;
    }
    // Có video thì cú này mới có trong danh sách: tải xong rồi mới phát để cột thông tin đủ ngay từ đầu
    await Promise.race([load(), wait(CLIP_WAIT_MS)]);
    setCheer((c) => (c?.record_id === record.record_id ? record : c));
  };
  useLiveRecords((e) => void onLive(e), tvLive(code));

  const { items, track } = list;
  // Thông tin lấy bản mới nhất (vd. vừa tắt hiện tên); video giữ bản của lượt đang chạy
  const item = track && (items?.find((i) => i.id === track.item.id) ?? track.item);

  return (
    <>
      {track?.item.video && item ? (
        <div className="absolute inset-0 flex flex-col landscape:flex-row">
          <div className="relative min-h-0 min-w-0 flex-1">
            <LoopPlayer
              key={track.turn}
              video={track.item.video}
              title={`${item.speed_kmh} km/h · ${item.display_name}`}
              plays={loopsForever(list) ? Infinity : PLAYS}
              paused={cheer !== null}
              onDone={() => dispatch({ type: "done", turn: track.turn })}
              onFail={() => dispatch({ type: "failed", turn: track.turn })}
            />
          </div>
          <aside aria-label="Thông tin kỷ lục" className="relative h-auto min-h-0 overflow-hidden border-cta portrait:border-t-4 sm:portrait:h-1/2 landscape:w-[clamp(20rem,28vw,34rem)] landscape:shrink-0 landscape:border-l-4">
            <RecordPanel key={item.id} item={item} hint={null} />
          </aside>
        </div>
      ) : (
        <TvIdle name={name} logoUrl={logoUrl} board={board} notice={board?.length === 0 ? "Chưa có kỷ lục nào" : undefined} />
      )}

      {cheer ? <LiveRecordTakeover key={cheer.record_id} record={cheer} onClose={closeCheer} unattended={{ item: items?.find((i) => i.id === cheer.record_id) ?? null }} /> : null}
    </>
  );
}

/** Màn chờ: chưa có video nào, chưa tải được, hoặc đang nghỉ vì mọi video đều lỗi.
 * Có kỷ lục (`board`) ⇒ logo + tên sân bên trái, bảng kỷ lục bên phải (người dùng 23/12); màn dọc: trên / dưới. */
export function TvIdle({ name, logoUrl, board = [], notice }: Brand & { board?: RecordBreakItem[]; /** Dòng dưới tên sân: link sai, chưa có kỷ lục */ notice?: string }) {
  const split = board.length > 0;
  return (
    <div className={cn("absolute inset-0 flex flex-col items-center justify-center gap-[4vh] bg-[#06180f] text-surface", split ? "px-[3vw] py-[3vh] landscape:flex-row landscape:gap-[3vw]" : "px-8")}>
      <div className={cn("flex flex-col items-center gap-[4vh] text-center", split && "landscape:w-[30vw] landscape:shrink-0")}>
        <SiteLogo url={logoUrl} className={cn("rounded-[3vh]! [&_svg]:size-3/5", split ? "size-[22vh] portrait:size-[12vh]" : "size-[22vh]")} />
        <p className={cn("leading-tight font-extrabold text-balance", split ? "text-[min(5.5vh,3.4vw)] portrait:text-[4vh]" : "text-[clamp(1.75rem,6vh,6rem)]")}>{name}</p>
        {notice ? <p className="text-[clamp(1rem,3vh,2.5rem)] text-balance text-surface/80">{notice}</p> : null}
      </div>
      {split ? <TvBoard items={board} /> : null}
    </div>
  );
}
