"use client";

import { useEffect, useState } from "react";
import { Modal } from "@/components/ui/modal";
import { errorText, write, type ApiError } from "@/lib/api/write";
import { toast } from "@/lib/feedback";
import { formatLongDate, formatVnd } from "@/lib/format";
import { pastNotice, trimPastBlocks } from "@/lib/past-hours";
import {
  CustomerPicker,
  customerErrors,
  customerPayload,
  emptyCustomer,
  type CustomerErrors,
  type CustomerState,
} from "./customer-picker";
import { blockKey, hourText, type Block } from "./block";
import { getQuote, sendCounterBooking } from "./requests";
import type { Calendar, CounterOrder, Quote, Selection } from "./types";
import { btnCls, btnPrimaryCls, ErrorBanner, Hint, InfoBanner, SummaryBox } from "./ui";
import { useLiveBlocks } from "./use-live-blocks";


/** Lỗi cho biết dữ liệu đã đổi ở máy khác: đóng hộp thoại và tải lại lịch (T-006 §9). */
export const STALE_CODES = ["E-003", "E-010", "E-012", "E-023", "E-024"];

/** 401/403 báo bằng toast (không gắn vào form). Trả true nếu đã xử lý. */
export function authFailure(error: ApiError): boolean {
  if (error.status === 401 || error.status === 403) {
    toast(errorText(error), undefined, "error");
    return true;
  }
  return false;
}

// ---------------------------------------------------------------------------------------------
// Đặt sân tại quầy: một đơn gồm 1–20 khối cùng ngày (chọn nhiều ô trên lưới – T-025; bỏ từng khối trong popup)
// ---------------------------------------------------------------------------------------------

type BookingProps = {
  selection: Selection;
  /** Chọn nhiều ô trên lưới (T-025): các khối đã gom sẵn; không có thì dùng một khối từ `selection`. */
  initialBlocks?: Block[];
  /** Lịch đang xem: tên sân. */
  calendar: Calendar;
  /** Giờ server (ms): khung vừa kết thúc tự rời khỏi đơn. */
  nowMs: number;
  onClose: () => void;
  /** Đã ghi thành công (cha tải lại lịch, tô sáng đơn mới). */
  onBooked: (order: CounterOrder) => void;
  /** Dữ liệu đổi ở máy khác (E-010…): cha đóng popup và tải lại lịch. */
  onStale: () => void;
  /** Chỉ tải lại lịch, giữ popup (sau 409 E-003: khối trùng được đánh dấu để bỏ đi; sau E-004: lấy giờ server mới). Null = tải lỗi. */
  onRefresh: () => Promise<Calendar | null>;
};

export function BookingDialog({ selection, initialBlocks, calendar, nowMs, onClose, onBooked, onStale, onRefresh }: BookingProps) {
  const [busy, setBusy] = useState(false);
  const { blocks, setBlocks, past, clearPast } = useLiveBlocks(
    initialBlocks?.length ? initialBlocks : [{ resource_code: selection.resourceCodes[0], start_hour: selection.startHour, end_hour: selection.endHour }],
    selection.date,
    nowMs,
    busy,
  );
  const [quotes, setQuotes] = useState<Record<string, Quote | string>>({});
  // Giờ trùng lịch server trả về (E-003); so theo giờ nên khối bị cắt phần đã qua vẫn giữ dấu đỏ
  const [conflicts, setConflicts] = useState<{ resource_code: string; start_hour: number }[]>([]);
  const [customer, setCustomer] = useState<CustomerState>(emptyCustomer);
  const [serverErrors, setServerErrors] = useState<CustomerErrors>({});
  const [submitted, setSubmitted] = useState(false);
  const [banner, setBanner] = useState("");
  const names = Object.fromEntries(calendar.resources.map((r) => [r.code, r.name]));

  // Giá từng khối (bỏ khối thì giữ giá các khối còn lại)
  useEffect(() => {
    let live = true;
    for (const bl of blocks) {
      const k = blockKey(bl);
      getQuote(bl.resource_code, selection.date, bl.start_hour, bl.end_hour).then((res) => {
        if (live) setQuotes((q) => ({ ...q, [k + "|" + bl.end_hour]: res.ok ? res.data : errorText(res.error) }));
      });
    }
    return () => {
      live = false;
    };
  }, [blocks, selection.date]);

  const quoteOf = (bl: Block) => quotes[blockKey(bl) + "|" + bl.end_hour];
  const allQuoted = blocks.every((bl) => typeof quoteOf(bl) === "object");
  const total = blocks.reduce((n, bl) => {
    const q = quoteOf(bl);
    return typeof q === "object" ? n + q.total_amount : n;
  }, 0);
  const isTaken = (bl: Block) => conflicts.some((c) => c.resource_code === bl.resource_code && c.start_hour >= bl.start_hour && c.start_hour < bl.end_hour);
  // Băng đỏ E-003 bảo bỏ khối đánh dấu đỏ: không còn khối đỏ nào (giờ trùng đã qua nên bị cắt, hoặc đã bỏ khối) thì thôi hiện
  const conflictGone = conflicts.length > 0 && !blocks.some(isTaken);
  const canSubmit = (customer.mode === "temp" || customer.picked !== null) && allQuoted && blocks.length > 0;

  async function submit() {
    setSubmitted(true);
    setBanner("");
    setServerErrors({});
    setConflicts([]);
    const errors = customerErrors(customer);
    const payload = customerPayload(customer);
    if (Object.keys(errors).length || !payload) return;
    clearPast();
    setBusy(true);
    try {
      const res = await write((key) => sendCounterBooking(key, { date: selection.date, blocks, customer: payload }));
      if (!res.ok) {
        const e = res.error;
        if (authFailure(e)) return;
        // E-003: có khối trùng lịch (không khối nào được tạo) → đánh dấu khối trùng, người dùng bỏ khối đó rồi đặt lại
        if (e.code === "E-003" && Array.isArray(e.extra.conflicts)) {
          setConflicts(e.extra.conflicts as { resource_code: string; start_hour: number }[]);
          setBanner("Có khối đã có người đặt. Bỏ các khối đánh dấu đỏ rồi đặt lại; chưa có khối nào được tạo.");
          void onRefresh();
          return;
        }
        // E-004: khung vừa hết giờ lúc đơn tới server. Lịch mới mang giờ server mới ⇒ phần đã qua tự bị cắt khi hết `busy`, người dùng bấm lại
        if (e.code === "E-004") {
          const fresh = await onRefresh();
          if (!fresh || !trimPastBlocks(blocks, selection.date, Date.parse(fresh.now)).past.length) setBanner(errorText(e));
          return;
        }
        if (e.code && STALE_CODES.includes(e.code)) {
          toast(errorText(e), undefined, "error");
          onStale();
          return;
        }
        if (e.code === "E-018" || e.code === "E-002") setServerErrors({ phone: errorText(e) });
        else if (e.code === "E-014") setServerErrors({ pick: errorText(e) });
        else setBanner(errorText(e));
        return;
      }
      const order = res.data as CounterOrder;
      const first = order.bookings[0];
      const where = order.bookings.length === 1 ? ` · ${names[blocks[0].resource_code] ?? ""} · ${hourText(blocks[0].start_hour)}–${hourText(blocks[0].end_hour)}` : ` · ${order.bookings.length} khối`;
      toast(`Đã đặt ${order.order_code}${where} cho ${first.customer.name}`, "Trạng thái: Chưa thanh toán · thu tiền tại quầy sau khi chơi");
      onBooked(order);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Đặt sân"
      footer={
        <>
          <button type="button" onClick={onClose} disabled={busy} className={btnCls}>
            Hủy
          </button>
          <button type="button" onClick={submit} disabled={busy || !canSubmit} className={btnPrimaryCls}>
            {busy ? "Đang đặt…" : blocks.length > 1 ? `Đặt ${blocks.length} khối` : "Đặt sân"}
          </button>
        </>
      }
    >
      {banner && !conflictGone ? <ErrorBanner>{banner}</ErrorBanner> : null}
      {past.length ? (
        <InfoBanner>
          {pastNotice(past, blocks.length ? "Kiểm tra lại giờ và tiền rồi bấm Đặt sân." : "Không còn khung nào để đặt. Đóng hộp này rồi chọn giờ khác trên lịch.")}
        </InfoBanner>
      ) : null}
      <SummaryBox>
        <p className="text-muted">{formatLongDate(selection.date)}</p>
        <ul className="divide-y divide-border">
          {blocks.map((bl) => {
            const q = quoteOf(bl);
            const bad = isTaken(bl);
            return (
              <li key={blockKey(bl)} className={`flex items-center gap-3 py-2 ${bad ? "text-danger" : ""}`}>
                <span className="min-w-0 flex-1">
                  <span className="font-semibold">
                    {bl.resource_code} · {names[bl.resource_code] ?? ""}
                  </span>
                  <span className="block text-sm">
                    {hourText(bl.start_hour)}–{hourText(bl.end_hour)}
                    {bad ? " · đã có người đặt" : typeof q === "object" ? ` · ${q.items.map((it) => it.label).filter((v, i, arr) => arr.indexOf(v) === i).join(", ")}` : ""}
                  </span>
                </span>
                <span className="tabular-nums">
                  {typeof q === "object" ? formatVnd(q.total_amount) : typeof q === "string" ? <span className="text-danger">Lỗi giá</span> : "…"}
                </span>
                {blocks.length > 1 ? (
                  <button
                    type="button"
                    aria-label={`Bỏ khối ${bl.resource_code} ${hourText(bl.start_hour)}–${hourText(bl.end_hour)}`}
                    onClick={() => setBlocks((all) => all.filter((x) => blockKey(x) !== blockKey(bl)))}
                    className="grid size-11 shrink-0 place-items-center rounded-md text-muted hover:text-danger sm:size-8"
                  >
                    ✕
                  </button>
                ) : null}
              </li>
            );
          })}
        </ul>
        {blocks.some((bl) => typeof quoteOf(bl) === "string") ? (
          <p role="alert" className="text-danger">
            {String(blocks.map(quoteOf).find((q) => typeof q === "string"))}
          </p>
        ) : null}
        <div className="flex gap-3 border-t border-border pt-1.5 font-semibold">
          <span>Tiền sân</span>
          <span className="ml-auto tabular-nums">{allQuoted ? formatVnd(total) : "đang tính giá…"}</span>
        </div>
      </SummaryBox>

      <CustomerPicker
        state={customer}
        onChange={setCustomer}
        submitted={submitted}
        serverErrors={serverErrors}
      />
      <Hint>Khách thanh toán tại quầy sau khi chơi — booking được tạo ở trạng thái Chưa thanh toán.</Hint>
    </Modal>
  );
}
