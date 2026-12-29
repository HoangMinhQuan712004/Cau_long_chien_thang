"use client";

import { useEffect, useId, useRef, useState } from "react";
import { TIERS } from "@/app/admin/hoi-vien/_components/member-params";
import { Button } from "@/components/ui/button";
import { Dropdown } from "@/components/ui/dropdown";
import { Field, fieldErrorId } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { RadioGroup } from "@/components/ui/radio-group";
import { type ApiError, errorText } from "@/lib/api/write";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/cn";
import { isValidPhone, normalizePhone } from "@/lib/phone";
import { MAX_MEMBERS } from "./types";

// Hộp Thêm người chơi (mục 335), dùng chung: Host (khách vãng lai / mời hội viên) và Admin ở Theo dõi sân (khách mới / hội viên
// có sẵn). Khung này giữ form khách, chống bấm hai lần, báo kết quả; lựa chọn thứ hai do nơi gọi vẽ.

export type GuestInput = Omit<components["schemas"]["AddGuestIn"], "version">;
/** `error` null = phòng vừa đổi, đã tải lại: giữ chữ đang gõ, `note` là câu báo. */
export type AddOutcome = { ok: true } | { ok: false; error: ApiError | null; note: string };

type Errors = { name?: string; phone?: string; tier?: string; form?: string };
/** `offer`: gợi ý dưới ô Số điện thoại thay cho câu lỗi, kèm một nút. */
export type Placed = Errors & { offer?: { text: string; label: string; onPick: () => void } };

/** Ô đầu của lựa chọn thứ hai: được đưa con trỏ vào khi mở và sau mỗi lần thêm. */
export type AddInputRef = React.RefObject<HTMLInputElement | null>;

export type AddKit = {
  /** `id` cho form của lựa chọn thứ hai (nút gửi ở chân hộp trỏ tới). */
  formId: string;
  /** Số mang sang từ form khách (bấm nút gợi ý). */
  phone: string;
  busy: boolean;
  /** Phòng đủ người hoặc đã đóng. */
  blocked: boolean;
  /** Gửi một lần dù bấm nhiều lần. */
  guard: (action: () => Promise<void>) => void;
  /** Thêm một người: xong thì báo "Đã thêm …" và dọn ô. Trả true khi đã thêm. */
  add: (name: string, action: () => Promise<AddOutcome>, onError: (e: ApiError) => void) => Promise<boolean>;
  /** Đặt lỗi vào form khách. */
  place: (p: Placed) => void;
  /** Sang lựa chọn thứ hai, mang theo số đang gõ. */
  showOther: () => void;
};

type Props = {
  count: number;
  /** false: phòng vừa đóng / hủy trong lúc hộp đang mở. */
  writable: boolean;
  /** "Hạng từ Khá"; null = phòng mở. */
  tierText: string | null;
  guest: {
    label: string;
    note: string;
    /** Phòng có khoảng hạng: bắt buộc chọn trình độ trước khi gửi. */
    tierRequired?: boolean;
    submit: (guest: GuestInput) => Promise<AddOutcome>;
    /** Lỗi riêng của nơi gọi; undefined = theo `placeGuestError`. */
    place?: (e: ApiError, kit: AddKit) => Placed | undefined;
  } | null;
  other: { label: string; submitLabel?: string; render: (kit: AddKit, inputRef: AddInputRef) => React.ReactNode } | null;
  onClose: () => void;
};

const EMPTY = { name: "", phone: "", gender: "", tier: "" };

/** Vẽ lựa chọn thứ hai như một component riêng (ref chỉ truyền qua prop). */
function Other({ render, kit, inputRef }: { render: (kit: AddKit, inputRef: AddInputRef) => React.ReactNode; kit: AddKit; inputRef: AddInputRef }) {
  return render(kit, inputRef);
}

function placeGuestError(e: ApiError, tierText: string | null): Placed {
  const text = errorText(e);
  if (e.code === "E-001") return /điện thoại/i.test(text) ? { phone: text } : { name: text };
  if (e.code === "E-002" || e.code === "E-ROOM-4") return { phone: text };
  if (e.code === "E-ROOM-13") return { tier: `Phòng chỉ nhận ${tierText ?? "đúng hạng"}. Chọn Trình độ phù hợp.` };
  return { form: text };
}

/** Nhập liền nhiều người: thêm xong hộp vẫn mở và con trỏ về ô đầu. */
export function AddPlayerDialog({ count, writable, tierText, guest, other, onClose }: Props) {
  const id = useId();
  const nameRef = useRef<HTMLInputElement>(null);
  const otherRef = useRef<HTMLInputElement>(null);
  const sending = useRef(false);
  const [tab, setTab] = useState<"guest" | "other">(guest ? "guest" : "other");
  const [v, setV] = useState(EMPTY);
  const [carried, setCarried] = useState("");
  const [errors, setErrors] = useState<Placed>({});
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const full = count >= MAX_MEMBERS;
  const blocked = full || !writable;

  // Sau khi Modal đã mở (effect của hộp con chạy trước), và khi đổi lựa chọn
  useEffect(() => {
    (tab === "guest" ? nameRef : otherRef).current?.focus();
  }, [tab]);

  const set = (patch: Partial<typeof EMPTY>, clear: keyof Errors) => {
    setV((x) => ({ ...x, ...patch }));
    setErrors((x) => ({ ...x, [clear]: undefined, form: undefined, ...(clear === "phone" ? { offer: undefined } : {}) }));
  };
  const show = (next: "guest" | "other", phone = "") => {
    setTab(next);
    setCarried(phone);
    setErrors({});
    setStatus("");
  };

  async function guard(action: () => Promise<void>) {
    if (sending.current || blocked) return;
    sending.current = true;
    setBusy(true);
    await action();
    sending.current = false;
    setBusy(false);
  }
  async function add(name: string, action: () => Promise<AddOutcome>, onError: (e: ApiError) => void): Promise<boolean> {
    let done = false;
    await guard(async () => {
      setErrors({});
      setStatus("");
      const r = await action();
      if (r.ok) {
        done = true;
        setV(EMPTY);
        setStatus(`Đã thêm ${name}`);
        (tab === "guest" ? nameRef : otherRef).current?.focus();
      } else if (r.error) onError(r.error);
      else setStatus(r.note);
    });
    return done;
  }
  const kit: AddKit = {
    formId: `${id}-other`,
    phone: carried,
    busy,
    blocked,
    guard: (action) => void guard(action),
    add,
    place: setErrors,
    showOther: () => show("other", normalizePhone(v.phone)),
  };

  function submitGuest(e: React.FormEvent) {
    e.preventDefault();
    if (!guest) return;
    const name = v.name.trim().replace(/\s+/g, " ");
    const phone = normalizePhone(v.phone);
    const bad: Errors = {};
    if (!name) bad.name = "Vui lòng nhập Họ tên.";
    if (!v.phone.trim()) bad.phone = "Vui lòng nhập Số điện thoại.";
    else if (!isValidPhone(phone)) bad.phone = "Số điện thoại không hợp lệ.";
    if (guest.tierRequired && !v.tier) bad.tier = "Vui lòng chọn Trình độ của khách.";
    if (bad.name || bad.phone || bad.tier) return setErrors(bad);
    const input = { full_name: name, phone, gender: (v.gender || null) as GuestInput["gender"], tier: (v.tier || null) as GuestInput["tier"] };
    void add(
      name,
      () => guest.submit(input),
      (err) => setErrors(guest.place?.(err, kit) ?? placeGuestError(err, tierText)),
    );
  }

  const tabs = [...(guest ? [["guest", guest.label] as const] : []), ...(other ? [["other", other.label] as const] : [])];
  const submitLabel = tab === "guest" ? "Thêm vào phòng" : other?.submitLabel;
  const { offer } = errors;

  return (
    <Modal
      sheet
      open
      onClose={onClose}
      size="medium"
      title="Thêm người chơi"
      subtitle={`${count}/${MAX_MEMBERS} người${tierText ? ` · ${tierText}` : ""}`}
      footer={
        <>
          {/* Đóng bằng chính <dialog> như ✕ / Esc: con trỏ về nút đã mở hộp */}
          <Button variant="secondary" onClick={(e) => e.currentTarget.closest("dialog")?.close()}>
            Xong
          </Button>
          {submitLabel ? (
            <Button type="submit" form={tab === "guest" ? `${id}-guest` : kit.formId} loading={busy} disabled={blocked}>
              {submitLabel}
            </Button>
          ) : null}
        </>
      }
    >
      {tabs.length > 1 ? (
        <div role="group" aria-label="Loại người chơi" className="flex gap-0.5 rounded-lg bg-background p-0.5">
          {tabs.map(([k, label]) => (
            <button
              key={k}
              type="button"
              aria-pressed={tab === k}
              onClick={() => show(k)}
              className={cn("h-11 flex-1 rounded-md px-3 text-sm font-medium focus-ring sm:h-8", tab === k ? "bg-surface text-foreground shadow-sm" : "text-muted hover:text-foreground")}
            >
              {label}
            </button>
          ))}
        </div>
      ) : null}

      {/* Luôn có trong cây để trình đọc màn hình đọc được lúc chữ đổi */}
      <p role="status" className={cn("text-sm font-semibold", !blocked && !status && "sr-only")}>
        {writable ? (
          <>
            {status ? <span className="text-primary">{status}</span> : null}
            {status && full ? " · " : ""}
            {full ? `Phòng đã đủ ${MAX_MEMBERS} người.` : ""}
          </>
        ) : (
          <span className="text-danger">Phòng đã đóng, không thêm được nữa.</span>
        )}
      </p>
      {errors.form ? (
        <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">
          {errors.form}
        </p>
      ) : null}

      {tab === "guest" && guest ? (
        <form id={`${id}-guest`} onSubmit={submitGuest} noValidate className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Họ tên" htmlFor={`${id}-name`} required error={errors.name ? <span role="alert">{errors.name}</span> : undefined}>
              <Input
                ref={nameRef}
                id={`${id}-name`}
                value={v.name}
                onChange={(e) => set({ name: e.target.value }, "name")}
                maxLength={100}
                autoComplete="off"
                required
                aria-invalid={errors.name ? true : undefined}
                aria-describedby={errors.name ? fieldErrorId(`${id}-name`) : undefined}
              />
            </Field>
            <Field
              label="Số điện thoại"
              htmlFor={`${id}-phone`}
              required
              error={
                offer ? (
                  <span role="alert" className="flex flex-wrap items-center gap-2">
                    {offer.text}
                    {/* Chữ về màu thường (đang nằm trong câu lỗi đỏ); viền làm vùng chạm hụt 2px nên nới thêm */}
                    <Button variant="secondary" type="button" disabled={busy || blocked} onClick={offer.onPick} className="text-foreground before:-inset-y-2">
                      {offer.label}
                    </Button>
                  </span>
                ) : errors.phone ? (
                  <span role="alert">{errors.phone}</span>
                ) : undefined
              }
            >
              <Input
                id={`${id}-phone`}
                type="tel"
                inputMode="tel"
                value={v.phone}
                onChange={(e) => set({ phone: e.target.value }, "phone")}
                maxLength={20}
                autoComplete="off"
                required
                aria-invalid={errors.phone || offer ? true : undefined}
                aria-describedby={errors.phone || offer ? fieldErrorId(`${id}-phone`) : undefined}
              />
            </Field>
          </div>
          {/* Cột trái ôm vừa ba lựa chọn để không rớt hàng */}
          <div className="grid gap-4 sm:grid-cols-[auto_1fr]">
            <RadioGroup
              name={`${id}-gender`}
              legend="Giới tính"
              value={v.gender}
              onChange={(gender) => set({ gender }, "form")}
              options={[
                { value: "male", label: "Nam" },
                { value: "female", label: "Nữ" },
                { value: "", label: "Bỏ trống" },
              ]}
            />
            <Field label="Trình độ" htmlFor={`${id}-tier`} required={guest.tierRequired} error={errors.tier ? <span role="alert">{errors.tier}</span> : undefined}>
              <Dropdown
                id={`${id}-tier`}
                value={v.tier}
                onChange={(tier) => set({ tier }, "tier")}
                placeholder={guest.tierRequired ? "Chọn trình độ" : "Chưa xếp hạng"}
                options={TIERS.map((x) => ({ value: x, label: x }))}
                className="max-sm:[&>button]:h-11 max-sm:[&>button]:text-sm"
              />
            </Field>
          </div>
          <p className="text-xs text-muted">{guest.note}</p>
        </form>
      ) : other ? (
        <Other render={other.render} kit={kit} inputRef={otherRef} />
      ) : null}
    </Modal>
  );
}
