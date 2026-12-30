"use client";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";
import { formatTime } from "@/lib/format";
import { Court, TOUCH } from "./court";
import { type BoardRoom, type Format, FORMAT_LABEL, FORMAT_NEED } from "./types";
import type { Lineup } from "./use-lineup";
import { MATCHES_READY } from "./utils";

type Props = {
  room: BoardRoom;
  lineup: Lineup;
  /** Được điều khiển: Host, hoặc người quản trị (mục 335). */
  canControl: boolean;
  /** Người chỉ xem: phòng đang do quầy điều khiển, không phải Host. */
  byDesk?: boolean;
  /** Từ xl sân nằm cạnh cột Thành viên của Admin nên hẹp lại: về hai hàng nút như điện thoại. */
  stacked?: boolean;
  busy: boolean;
  /** Lúc tải gần nhất, để so với giờ cho phép bắt đầu trận (không đọc đồng hồ khi render). */
  nowMs: number;
  onFormat: (f: Format) => void;
  onDraw: () => void;
  onStart: () => void;
  onFinish: () => void;
};

/** Thể thức, Bốc, Bắt đầu / Kết thúc trận và sân vẽ: dùng chung cho màn Host và Theo dõi sân của Admin. */
export function MatchBoard({ room, lineup, canControl, byDesk = false, stacked = false, busy, nowMs, onFormat, onDraw, onStart, onFinish }: Props) {
  const cur = room.current_match;
  const playing = cur?.status === "playing";
  const drawn = cur?.status === "drawn";
  const need = FORMAT_NEED[room.format];
  const waitingAll = room.members.filter((m) => m.queue_state === "waiting");
  const onCourt = new Set([...(cur?.team_a ?? []), ...(cur?.team_b ?? [])].map((p) => p.member_id));
  const hostMemberId = room.members.find((m) => m.role === "host")?.id ?? -1;
  const { editor, placedIds } = lineup;
  const placedCount = placedIds.size;
  const editWaiting = waitingAll.filter((m) => !(editor ? placedIds : onCourt).has(m.id));
  const beforeStart = nowMs < Date.parse(room.can_start_from);
  // E-ROOM-10: chỉ bắt đầu trận từ 15 phút trước giờ chơi – nói rõ giờ thay vì để nút mờ không lý do
  const startHint = `Bắt đầu trận được từ ${formatTime(room.can_start_from)} (15 phút trước giờ chơi)`;

  return (
    <section className={cn("overflow-hidden rounded-card bg-surface shadow-card", canControl && "select-none")} aria-label="Điều khiển trận">
      {/* Điện thoại: hàng 1 Thể thức … Bắt đầu trận (phải), hàng 2 Bốc · trạng thái.
          Máy tính: hai hàng bỏ khung (lg:contents) thành một hàng Thể thức · trạng thái · Bốc · Bắt đầu */}
      <div className={cn("flex flex-col gap-3 p-4", stacked ? "lg:max-xl:flex-row lg:max-xl:items-center lg:max-xl:gap-4" : "lg:flex-row lg:items-center lg:gap-4")} hidden={!MATCHES_READY}>
        <div className={cn("flex items-center justify-between gap-3", stacked ? "lg:max-xl:contents" : "lg:contents")}>
          <div className={cn("flex min-w-0 items-center gap-3", stacked ? "lg:max-xl:order-1" : "lg:order-1")}>
            <span className="text-sm font-semibold text-muted max-sm:sr-only" id="fmt-label">
              Thể thức
            </span>
            <div role="group" aria-labelledby="fmt-label" className="flex rounded-lg border border-border-strong p-0.5">
              {(["2v2", "1v1"] as Format[]).map((f) => (
                <button
                  key={f}
                  type="button"
                  aria-pressed={room.format === f}
                  disabled={!canControl || playing || busy}
                  onClick={() => room.format !== f && onFormat(f)}
                  className={cn(
                    "h-8 rounded-md px-3 text-sm font-semibold focus-ring disabled:cursor-not-allowed sm:px-3.5",
                    room.format === f ? "bg-primary-hover text-surface" : "text-muted enabled:hover:bg-primary-softer",
                    playing && "opacity-50",
                    TOUCH,
                  )}
                >
                  {FORMAT_LABEL[f]}
                </button>
              ))}
            </div>
          </div>
          {canControl ? (
            playing ? (
              <Button variant="cta" onClick={onFinish} className={cn("h-11 shrink-0 px-4 sm:h-11 sm:px-5 sm:text-sm", stacked ? "lg:max-xl:order-4" : "lg:order-4")}>
                Kết thúc trận
              </Button>
            ) : (
              <Button
                variant="cta"
                className={cn("h-11 shrink-0 px-4 sm:h-11 sm:px-5 sm:text-sm", stacked ? "lg:max-xl:order-4" : "lg:order-4")}
                onClick={onStart}
                loading={busy}
                disabled={!drawn || lineup.hasDraft || beforeStart}
                title={!drawn || lineup.hasDraft ? `Cần đủ ${need} người` : beforeStart ? startHint : undefined}
              >
                Bắt đầu trận
              </Button>
            )
          ) : null}
        </div>
        <div className={cn("flex items-center gap-3", stacked ? "lg:max-xl:contents" : "lg:contents")}>
          {canControl && !playing ? (
            <Button
              variant="secondary"
              className={cn("h-11 shrink-0 sm:h-11", stacked ? "lg:max-xl:order-3" : "lg:order-3")}
              onClick={onDraw}
              loading={busy}
              disabled={waitingAll.length < need}
            >
              {drawn ? "Bốc lại" : "Bốc ngẫu nhiên"}
            </Button>
          ) : null}
          {/* Điện thoại: bỏ câu hướng dẫn dài khi đã có đội hình; vẫn giữ giờ được bắt đầu trận */}
          <p className={cn("min-w-0 flex-1 text-sm text-muted", stacked ? "lg:max-xl:order-2" : "lg:order-2", drawn && !(canControl && beforeStart) && "max-lg:hidden")} role="status">
            {playing && cur ? (
              <span className="inline-flex items-center gap-2 font-medium text-foreground">
                <span aria-hidden className="size-2 rounded-full bg-danger" />
                Trận #{cur.no} đang chơi{cur.started_at ? ` · bắt đầu ${formatTime(cur.started_at)}` : ""}
              </span>
            ) : canControl && lineup.hasDraft && placedCount < need ? (
              `Cần đủ ${need} người · đã xếp ${placedCount}/${need} · bản nháp trên máy bạn, chưa lưu`
            ) : canControl && drawn && beforeStart ? (
              `Đội hình đã lưu · ${startHint}`
            ) : canControl && drawn ? (
              "Đội hình đã lưu · bấm “Bắt đầu trận” khi sẵn sàng · đổi thể thức sẽ xóa đội hình"
            ) : drawn ? (
              "Đổi thể thức sẽ xóa kết quả bốc · chỉ chốt khi bấm “Bắt đầu trận”"
            ) : canControl && placedCount > 0 ? (
              `Cần đủ ${need} người · đã xếp ${placedCount}/${need} · bản nháp trên máy bạn, chưa lưu`
            ) : waitingAll.length >= need ? (
              `Đủ người · ${Math.min(waitingAll.length, need)}/${need} cho ${FORMAT_LABEL[room.format]}`
            ) : (
              `Chưa đủ người · cần ${need} (đang có ${waitingAll.length})`
            )}
          </p>
        </div>
      </div>
      <Court
        format={cur?.format ?? room.format}
        teamA={cur?.team_a ?? []}
        teamB={cur?.team_b ?? []}
        hostId={hostMemberId}
        state={playing ? "playing" : drawn || (editor && placedCount > 0) ? "drawn" : "idle"}
        matchNo={cur?.no}
        hint={!MATCHES_READY ? "Bốc cặp và ghi kết quả trận sẽ có ở bản cập nhật sau" : canControl ? "Bấm “Bốc ngẫu nhiên” hoặc kéo / chọn người vào sân" : byDesk ? "Quầy sẽ xếp người chơi vào sân" : "Host sẽ bốc ngẫu nhiên để xếp người chơi vào sân"}
        waiting={editWaiting}
        editor={editor}
        onWaitingDrag={editor ? (e, m) => lineup.dragMember(m)?.(e) : undefined}
        onWaitingPick={editor ? lineup.pickMember : undefined}
      />
    </section>
  );
}
