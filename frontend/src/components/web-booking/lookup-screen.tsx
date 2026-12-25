"use client";

import { useEffect, useId, useRef, useState } from "react";
import { errorText } from "@/lib/api/write";
import { formatDateTime, formatLongDate, formatVnd } from "@/lib/format";
import { isValidPhone, normalizePhone } from "@/lib/phone";
import { BankBox, mmss, useCountdown } from "./pay-parts";
import { lookupBooking } from "./requests";
import type { Lookup, LookupStatus } from "./types";

// /tra-cuu: Mã booking + SĐT → thẻ kết quả. Sai mã hay sai SĐT cùng một thông báo (T-008 AC25–AC27).

const hhmm = (t: string) => t.slice(0, 5);

const BADGE: Record<LookupStatus, { label: string; cls: string }> = {
  paid: { label: "Đã thanh toán", cls: "bg-primary-softer text-primary" },
  unpaid: { label: "Chưa thanh toán", cls: "bg-blk-unpaid text-blk-unpaid-fg" },
  uncollectible: { label: "Không thu được", cls: "bg-blk-bad text-blk-bad-fg" },
  cancelled: { label: "Đã hủy", cls: "bg-danger-soft text-danger" },
  pending: { label: "Đang chờ thanh toán", cls: "bg-blk-unpaid text-blk-unpaid-fg" },
  expired: { label: "Giữ chỗ hết hạn", cls: "bg-blk-bad text-blk-bad-fg" },
};

export function LookupScreen({ hotline }: { hotline: string }) {
  const ids = { code: useId(), phone: useId() };
  const [code, setCode] = useState("");
  const [phone, setPhone] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Lookup | null>(null);
  const query = useRef<{ code: string; phone: string } | null>(null);
  const resultRef = useRef<HTMLDivElement>(null);

  const errCode = !code.trim() ? "Vui lòng nhập mã booking." : "";
  const normalized = normalizePhone(phone);
  const errPhone = !isValidPhone(normalized) ? "Số điện thoại không hợp lệ — cần đủ 10 số." : "";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitted(true);
    setError("");
    if (errCode || errPhone) return;
    setBusy(true);
    setResult(null);
    const q = { code: code.trim(), phone: normalized };
    const res = await lookupBooking(q.code, q.phone);
    setBusy(false);
    if (res.ok) {
      query.current = q;
      setResult(res.data);
      // Điện thoại: kết quả nằm dưới form, đưa vào tầm nhìn.
      setTimeout(() => resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
    } else {
      query.current = null;
      setError(res.error.code === "E-WEB-7" || res.error.status === 404 ? "Không tìm thấy booking. Kiểm tra lại mã và số điện thoại." : errorText(res.error));
    }
  }

  // Booking đang chờ thanh toán: hỏi lại trạng thái mỗi 3 giây (tab ẩn: thưa hơn) tới khi có kết quả cuối.
  const pending = result?.status === "pending";
  useEffect(() => {
    if (!pending) return;
    let stop = false;
    let ticks = 0;
    const id = setInterval(async () => {
      ticks += 1;
      if (document.visibilityState !== "visible" && ticks % 4 !== 0) return;
      const q = query.current;
      if (!q) return;
      const res = await lookupBooking(q.code, q.phone);
      if (!stop && res.ok) setResult(res.data);
    }, 3000);
    return () => {
      stop = true;
      clearInterval(id);
    };
  }, [pending]);

  const field = "w-full rounded-lg border bg-surface px-3 py-2.5 text-sm";
  return (
    <div className="mx-auto w-full max-w-xl space-y-5">
      <form onSubmit={submit} noValidate className="rounded-2xl border border-border bg-surface p-5 sm:p-6">
        <h1 className="text-2xl font-bold">Tra cứu booking / vé</h1>
        <p className="mt-1 text-sm text-muted">Nhập mã booking (hoặc mã check-in của vé sự kiện) và số điện thoại đã dùng khi đặt.</p>
        <div className="mt-4 space-y-4">
          <div>
            <label htmlFor={ids.code} className="mb-1 block text-sm font-medium">
              Mã booking <span className="text-danger">*</span>
            </label>
            <input
              id={ids.code}
              value={code}
              maxLength={40}
              autoComplete="off"
              autoCapitalize="characters"
              placeholder="BK-20261020-023"
              onChange={(e) => {
                setCode(e.target.value);
                setError("");
              }}
              aria-invalid={Boolean(submitted && errCode) || undefined}
              className={`${field} ${submitted && errCode ? "border-danger" : "border-border"}`}
            />
            {submitted && errCode ? <p className="mt-1 text-xs text-danger">{errCode}</p> : null}
          </div>
          <div>
            <label htmlFor={ids.phone} className="mb-1 block text-sm font-medium">
              Số điện thoại <span className="text-danger">*</span>
            </label>
            <input
              id={ids.phone}
              value={phone}
              inputMode="tel"
              autoComplete="tel"
              maxLength={16}
              onChange={(e) => {
                setPhone(e.target.value);
                setError("");
              }}
              aria-invalid={Boolean(submitted && errPhone) || undefined}
              className={`${field} ${submitted && errPhone ? "border-danger" : "border-border"}`}
            />
            {submitted && errPhone ? <p className="mt-1 text-xs text-danger">{errPhone}</p> : null}
          </div>
        </div>
        {error ? (
          <p role="alert" className="mt-4 rounded-lg border border-danger/40 bg-danger/10 p-3 text-sm text-danger">
            {error}
          </p>
        ) : null}
        <button type="submit" disabled={busy} className="mt-5 w-full rounded-lg bg-primary px-4 py-3 text-sm font-semibold text-white disabled:opacity-60">
          {busy ? "Đang tra cứu…" : "Tra cứu"}
        </button>
      </form>

      <div ref={resultRef} className="scroll-mt-20">
        {result ? <ResultCard result={result} hotline={hotline} /> : null}
      </div>
    </div>
  );
}

// T-023 AC21: tra cứu mã đơn vé / mã vé trả `kind:"ticket"` + khối `event`.
const ticketOf = (r: Lookup) => (r.kind === "ticket" ? r.event : null);
const TICKET_STATUS = { paid: "Đã thanh toán", unpaid: "Chưa thanh toán", uncollectible: "Không thu được", cancelled: "Đã hủy" } as const;

function ResultCard({ result: r, hotline }: { result: Lookup; hotline: string }) {
  const ticket = ticketOf(r);
  const left = useCountdown(r.pending?.expires_at ?? null, r.pending?.server_now ?? null);
  const badge = BADGE[r.status];
  // Giữ chỗ về 0 nhưng server chưa báo hết hạn (ân hạn nhận tiền): hiện nhãn hết giờ, vẫn hỏi tiếp.
  const timedOut = r.status === "pending" && left === 0;
  const money =
    r.status === "paid"
      ? `${formatVnd(r.amount)} · ${r.payment_method_label ?? "Chuyển khoản"}`
      : r.status === "uncollectible"
        ? formatVnd(r.amount)
        : r.status === "cancelled"
          ? "Đã hủy" // tổng đã về 0 khi hủy hết; không nêu lý do (T-051 AC11)
          : `${formatVnd(r.amount)} · Chưa thanh toán`;

  return (
    <section className="rounded-2xl border border-border bg-surface p-5 sm:p-6" aria-label={`Kết quả ${r.order_code}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold text-primary">{r.order_code}</h2>
        <span className={`rounded-full px-3 py-1 text-xs font-semibold ${timedOut ? BADGE.expired.cls : badge.cls}`}>{timedOut ? "Hết thời gian giữ chỗ" : badge.label}</span>
      </div>

      {r.status === "pending" && r.pending ? (
        // data-no-install: đang chờ chuyển khoản, không mời cài app
        <div data-no-install className="mt-4 space-y-3">
          {/* T-075 AC13: hết giờ ⇒ ẩn hẳn QR, số tài khoản, nội dung chuyển khoản (không chỉ làm mờ) */}
          {r.pending.bank && !timedOut ? <BankBox bank={r.pending.bank} amount={r.pending.amount} payRef={r.pending.pay_ref} /> : null}
          <p role="status" className="flex items-center gap-2 rounded-lg border border-border bg-primary-softer px-4 py-3 text-sm">
            <span aria-hidden className="size-4 shrink-0 animate-spin rounded-full border-2 border-border border-t-primary" />
            {timedOut
              ? "Đã hết thời gian giữ chỗ, đang chờ hệ thống xác nhận lần cuối…"
              : `Đang chờ xác nhận thanh toán… Giữ chỗ còn ${left == null ? "--:--" : mmss(left)}.`}
          </p>
          {timedOut ? <p className="text-sm text-muted">Nếu bạn đã chuyển khoản, vui lòng liên hệ {hotline} kèm mã booking để được hỗ trợ.</p> : null}
        </div>
      ) : null}

      <dl className="mt-4 space-y-2.5 text-sm">
        <Row label="Ngày" value={formatLongDate(r.play_date)} />
        <Row label="Người đặt" value={`${r.customer_name} · ${r.phone_masked ?? "—"}`} />
        {ticket ? (
          <>
            <Row label="Sự kiện" value={ticket.name} />
            <Row label="Giờ" value={`${hhmm(ticket.start_time)} – ${hhmm(ticket.end_time)}`} />
            <Row label="Sân" value={ticket.resource_names.join(", ")} />
            <Row label="Số vé" value={String(ticket.seats)} />
          </>
        ) : (
          r.status === "cancelled" ? null : <Row label="Tổng giờ" value={`${r.hours} giờ`} />
        )}
        <Row label="Số tiền" value={money} />
        {r.status === "paid" && r.paid_at ? <Row label="Thời gian TT" value={formatDateTime(r.paid_at)} /> : null}
      </dl>

      {ticket ? (
        <>
          <h3 className="mt-4 text-xs font-semibold tracking-wide text-muted uppercase">Mã check-in</h3>
          {ticket.tickets.length > 0 ? (
            <ul className="mt-2 divide-y divide-border rounded-lg border border-border">
              {ticket.tickets.map((t) => (
                <li key={t.code} className="flex flex-wrap items-baseline justify-between gap-x-4 px-3 py-2.5 text-sm">
                  <span className="font-medium">{t.code}</span>
                  <span>{TICKET_STATUS[t.pay_status]}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-sm text-muted">Vé sẽ có khi nhận được tiền.</p>
          )}
        </>
      ) : (
        <>
        {/* Danh sách sân / giờ của đơn; khách chỉ thấy MÃ ĐƠN, không thấy mã khối (T-019 AC2, AC7) */}
      <h3 className="mt-4 text-xs font-semibold tracking-wide text-muted uppercase">Sân và khung giờ</h3>
      <ul className="mt-2 divide-y divide-border rounded-lg border border-border">
        {r.items.map((it) => (
          <li key={it.code} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 px-3 py-2.5 text-sm">
            <span className="font-medium">{it.resource_name}</span>
            <span>
              {hhmm(it.start_time)} – {hhmm(it.end_time)} ({it.hours} giờ)
            </span>
            <span className="tabular-nums text-muted">{formatVnd(it.amount)}</span>
          </li>
        ))}
      </ul>

        </>
      )}

      <p className="mt-4 border-t border-border pt-3 text-sm text-muted">
        {r.status === "expired"
          ? `Booking chưa thanh toán trong thời gian giữ chỗ nên đã hết hạn. Nếu bạn đã chuyển khoản, vui lòng gọi hotline ${hotline} kèm mã booking.`
          : r.status === "cancelled"
            ? `Booking này đã bị sân hủy. Cần hỗ trợ, vui lòng gọi hotline ${hotline}.`
            : `Cần đổi giờ / hủy sân? Vui lòng gọi hotline ${hotline}.`}
      </p>
    </section>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="grid grid-cols-[7rem_1fr] gap-3">
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 break-words font-medium">{value}</dd>
    </div>
  );
}
