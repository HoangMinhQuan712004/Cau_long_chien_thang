"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { IconButton } from "@/components/ui/icon-button";
import { ChevronLeftIcon, ChevronRightIcon } from "@/components/ui/icons";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { usePolling } from "@/hooks/use-polling";
import { errorText } from "@/lib/api/write";
import { toast } from "@/lib/feedback";
import { addDaysIso, formatTime, todayVn } from "@/lib/format";
import { ConfirmDialog } from "../confirm-dialog";
import { hostNotReady, hostReady } from "./board";
import { MonitorBookingCard } from "./booking-card";
import { MonitorRoomCard } from "./room-card";
import { type MonitorTarget, RoomDetailDialog } from "./room-detail-dialog";
import { getMonitorDay, openRoom } from "./requests";
import type { MonitorAccess, MonitorBooking, MonitorCourt, MonitorDay } from "./types";

// /admin/theo-doi-san (T-069): mỗi sân một hàng, các phòng trong ngày cuộn ngang (như Danh sách sân, T-054).
// Người có quyền điều khiển (mục 335) thấy thêm lượt chưa có phòng và mở phòng được; người khác chỉ xem. Hôm nay tự tải lại mỗi 10 giây; ngày khác không tự tải lại.

const REFRESH_MS = 10_000;
const LIMIT_DAYS = 365; // API chỉ nhận ±1 năm quanh hôm nay

export function MonitorScreen({ access }: { access: MonitorAccess }) {
  const [today] = useState(() => todayVn());
  const [date, setDate] = useState(today);
  const [data, setData] = useState<MonitorDay | null>(null);
  const [error, setError] = useState("");
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const [target, setTarget] = useState<MonitorTarget | null>(null);
  const [opening, setOpening] = useState<{ booking: MonitorBooking; courtName: string } | null>(null);
  const seq = useRef(0);
  const isToday = date === today;

  const load = useCallback(async (day: string) => {
    const mine = ++seq.current;
    const res = await getMonitorDay(day);
    if (mine !== seq.current) return; // chỉ nhận kết quả của ngày đang xem
    if (res.ok) {
      setData(res.data);
      setError("");
      setUpdatedAt(new Date().toISOString());
    } else if (res.error.status === 403) setError("Bạn không có quyền xem Theo dõi sân.");
    else if (res.error.status !== 401) setError(errorText(res.error));
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- tải khi đổi ngày
    void load(date);
  }, [load, date]);
  usePolling(() => {
    if (isToday) void load(date);
  }, REFRESH_MS);

  const shown = data && data.date === date ? data : null;
  const courts = useMemo(() => shown?.courts ?? [], [shown]);
  const totals = useMemo(() => {
    const all = courts.flatMap((c) => c.rooms);
    return { playing: all.filter((r) => r.status === "playing").length, upcoming: all.filter((r) => r.status === "upcoming").length, ended: all.filter((r) => r.status === "ended").length, total: all.length };
  }, [courts]);
  const withoutRoom = access.manage ? courts.reduce((n, c) => n + c.bookings_without_room.length, 0) : 0;

  const go = (d: string) => {
    if (d >= addDaysIso(today, -LIMIT_DAYS) && d <= addDaysIso(today, LIMIT_DAYS)) setDate(d);
  };

  return (
    <div className="space-y-4">
      <PageHeader title="Theo dõi sân" description={access.manage ? "Bấm vào phòng để thêm người chơi và điều khiển trận." : "Các phòng chơi theo từng sân, chỉ xem."} />

      {/* Bộ chọn ngày ở hàng riêng: để tiêu đề không bị ép hẹp ở điện thoại */}
      <div className="flex flex-wrap items-center gap-2">
        <IconButton icon={<ChevronLeftIcon />} label="Ngày trước" onClick={() => go(addDaysIso(date, -1))} disabled={date <= addDaysIso(today, -LIMIT_DAYS)} />
        <DatePicker value={date} today={today} onChange={go} className="min-w-0 flex-1 sm:w-56 sm:flex-none" />
        <IconButton icon={<ChevronRightIcon />} label="Ngày sau" onClick={() => go(addDaysIso(date, 1))} disabled={date >= addDaysIso(today, LIMIT_DAYS)} />
        {isToday ? null : (
          <Button variant="secondary" onClick={() => go(today)}>
            Hôm nay
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
        {shown ? (
          <>
            <span>
              <b className="text-foreground tabular-nums">{totals.playing}</b> đang chơi · <b className="text-foreground tabular-nums">{totals.upcoming}</b> sắp tới ·{" "}
              <b className="text-foreground tabular-nums">{totals.ended}</b> đã kết thúc
              {withoutRoom ? (
                <>
                  {" "}
                  · <b className="text-foreground tabular-nums">{withoutRoom}</b> chưa có phòng
                </>
              ) : null}
            </span>
            <span role="status" className="text-xs">
              {isToday && updatedAt ? `Tự cập nhật mỗi 10 giây · lúc ${formatTime(updatedAt)}` : "Ngày đã chọn không tự cập nhật"}
            </span>
          </>
        ) : null}
      </div>

      {error ? (
        <div role="alert" className="rounded-card bg-surface p-8 text-center shadow-card">
          <p className="font-semibold">{error}</p>
          <Button className="mt-4" onClick={() => void load(date)}>
            Thử lại
          </Button>
        </div>
      ) : !shown ? (
        <MonitorSkeleton />
      ) : courts.length === 0 ? (
        <p className="rounded-card bg-surface p-8 text-center text-muted shadow-card">Chưa có sân nào.</p>
      ) : (
        <div className="space-y-4">
          {courts.map((c) => (
            <CourtRow
              key={c.resource_code}
              court={c}
              bookings={access.manage ? c.bookings_without_room : []}
              onOpen={(id) => setTarget({ id, courtName: c.resource_name })}
              onOpenBooking={access.createMember ? (booking) => setOpening({ booking, courtName: c.resource_name }) : undefined}
            />
          ))}
        </div>
      )}

      <RoomDetailDialog key={target?.id ?? "none"} target={target} live={isToday} access={access} onClose={() => setTarget(null)} onChanged={() => void load(date)} />
      {opening ? (
        <ConfirmDialog
          title={`Mở phòng cho ${opening.booking.customer_name}?`}
          body={`${opening.booking.customer_name} sẽ thành hội viên và là Host; mật khẩu ban đầu là số điện thoại đã đặt sân.`}
          confirmLabel="Mở phòng"
          onClose={() => setOpening(null)}
          onConfirm={async () => {
            const res = await openRoom(opening.booking.booking_code);
            void load(date);
            if (!res.ok) return errorText(res.error);
            setOpening(null);
            if (!hostReady(res.data)) toast(...hostNotReady(res.data), "info");
            setTarget({ id: res.data.room.room_id, courtName: opening.courtName, detail: res.data });
            return null;
          }}
        />
      ) : null}
    </div>
  );
}

/** Một sân: tiêu đề + hàng phòng cuộn ngang (điện thoại tràn sát mép, có snap; vùng cuộn focus được nên dùng được phím mũi tên). */
function CourtRow({ court: c, bookings, onOpen, onOpenBooking }: { court: MonitorCourt; bookings: MonitorBooking[]; onOpen: (roomId: number) => void; onOpenBooking?: (b: MonitorBooking) => void }) {
  // Phòng và lượt chưa có phòng xếp chung theo giờ
  const cards = [
    ...c.rooms.map((r) => ({ key: `r${r.room_id}`, at: Date.parse(r.start_at), card: <MonitorRoomCard room={r} onOpen={() => onOpen(r.room_id)} /> })),
    ...bookings.map((b) => ({ key: b.booking_code, at: Date.parse(b.start_at), card: <MonitorBookingCard booking={b} onOpen={onOpenBooking && (() => onOpenBooking(b))} /> })),
  ].sort((x, y) => x.at - y.at);
  return (
    <section aria-label={c.resource_name} className="rounded-card bg-surface p-4 shadow-card">
      <h2 className="flex flex-wrap items-center gap-2 font-bold">
        {c.resource_name}
        <span className="text-xs font-normal text-muted tabular-nums">{c.rooms.length ? `${c.rooms.length} phòng` : ""}</span>
        {c.is_active ? null : <Badge variant="neutral">Ngừng hoạt động</Badge>}
      </h2>
      {cards.length === 0 ? (
        <p className="mt-3 rounded-lg bg-background px-3 py-4 text-center text-sm text-muted">Không có phòng</p>
      ) : (
        <div
          role="group"
          tabIndex={0}
          aria-label={`Các phòng của ${c.resource_name}`}
          className="-mx-4 mt-3 flex snap-x snap-mandatory scroll-px-4 gap-3 overflow-x-auto px-4 pb-2 focus-ring sm:mx-0 sm:snap-none sm:px-0"
        >
          {cards.map((x) => (
            <div key={x.key} className="flex w-[80%] max-w-72 shrink-0 snap-start sm:w-72">
              {x.card}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

function MonitorSkeleton() {
  return (
    <div className="space-y-4" aria-busy>
      <p role="status" className="sr-only">
        Đang tải…
      </p>
      {[0, 1, 2].map((i) => (
        <div key={i} className="rounded-card bg-surface p-4 shadow-card">
          <Skeleton className="h-5 w-24" />
          <div className="mt-3 flex gap-3 overflow-hidden">
            {[0, 1, 2].map((j) => (
              <Skeleton key={j} className="h-36 w-72 shrink-0 rounded-xl" />
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
