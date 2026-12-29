import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { hourRange } from "../utils";
import type { MonitorBooking } from "./types";

/** Lượt đặt online chưa có phòng vì người đặt chưa là hội viên (KV-15). `onOpen` trống: thiếu quyền Hội viên. */
export function MonitorBookingCard({ booking: b, onOpen }: { booking: MonitorBooking; onOpen?: () => void }) {
  return (
    <div className="flex w-full flex-col gap-2 rounded-xl border border-dashed border-border-strong bg-surface p-3">
      <span className="flex items-center justify-between gap-2">
        <b className="text-base tabular-nums">{hourRange(b.start_at, b.end_at)}</b>
        <Badge variant="warning">Chưa có phòng</Badge>
      </span>
      <span className="truncate text-sm">
        Người đặt: <b className="font-semibold">{b.customer_name}</b>
      </span>
      <span className="text-xs text-muted tabular-nums">{b.booking_code}</span>
      {onOpen ? (
        <Button className="mt-auto h-11 w-full sm:h-10" onClick={onOpen} aria-label={`Mở phòng cho ${b.customer_name}, ${hourRange(b.start_at, b.end_at)}`}>
          Mở phòng
        </Button>
      ) : (
        <span className="mt-auto text-xs text-muted">Cần quyền Hội viên để mở phòng.</span>
      )}
    </div>
  );
}
