"use client";

import { useEffect, useId, useRef, useState } from "react";
import { TIERS } from "@/app/admin/hoi-vien/_components/member-params";
import { searchMembers } from "@/components/booking-engine/requests";
import type { MemberHit } from "@/components/booking-engine/types";
import { Button } from "@/components/ui/button";
import { Dropdown } from "@/components/ui/dropdown";
import { Field, fieldErrorId } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { RadioGroup } from "@/components/ui/radio-group";
import { type ApiError, errorText } from "@/lib/api/write";
import { cn } from "@/lib/cn";
import { formatPhone, isValidPhone, normalizePhone } from "@/lib/phone";
import { MAX_MEMBERS } from "../types";
import type { GuestInput } from "./requests";

/** `error` null = phòng vừa đổi, đã tải lại: giữ chữ đang gõ, bấm lại là được. */
export type AddOutcome = { ok: true } | { ok: false; error: ApiError | null; note: string };

type Props = {
  count: number;
  /** false: phòng vừa đóng / hủy trong lúc hộp đang mở. */
  writable: boolean;
  /** "Hạng từ Khá"; null = phòng mở. */
  tierText: string | null;
  /** Mã HV đang ở trong phòng. */
  inRoom: ReadonlySet<string>;
  canCreate: boolean;
  canSearch: boolean;
  onGuest: (guest: GuestInput) => Promise<AddOutcome>;
  onMember: (memberCode: string) => Promise<AddOutcome>;
  onClose: () => void;
};

type Errors = { name?: string; phone?: string; tier?: string; member?: string; form?: string };
const EMPTY = { name: "", phone: "", gender: "", tier: "" };

/** Lỗi của máy chủ → ô cần sửa. `member`: đang thêm hội viên có sẵn. */
function placeError(e: ApiError, tierText: string | null, member: boolean): Errors {
  const text = errorText(e);
  const range = tierText ?? "đúng hạng";
  if (member) return { member: e.code === "E-ROOM-13" ? `Phòng chỉ nhận ${range}. Xếp hạng cho hội viên này ở màn Hội viên trước.` : text };
  switch (e.code) {
    case "E-001":
      return /điện thoại/i.test(text) ? { phone: text } : { name: text };
    case "E-MEM-1":
      return { phone: `Số này đã có hồ sơ khách tên ${String(e.extra.full_name ?? "khác")}. Kiểm tra lại họ tên hoặc số điện thoại.` };
    case "E-002":
    case "E-018":
    case "E-MEM-10":
    case "E-ROOM-4":
      return { phone: text };
    case "E-ROOM-13":
      return { tier: `Phòng chỉ nhận ${range}. Chọn Trình độ phù hợp.` };
    default:
      return { form: text };
  }
}

/** Thêm người chơi (mục 335): nhập liền nhiều người, thêm xong hộp vẫn mở và con trỏ về ô đầu. */
export function AddPlayerDialog({ count, writable, tierText, inRoom, canCreate, canSearch, onGuest, onMember, onClose }: Props) {
  const id = useId();
  const nameRef = useRef<HTMLInputElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const sending = useRef(false);
  const [tab, setTab] = useState<"guest" | "member">(canCreate ? "guest" : "member");
  const [v, setV] = useState(EMPTY);
  const [q, setQ] = useState("");
  const [found, setFound] = useState<{ q: string; hits: MemberHit[]; error: string } | null>(null);
  const [errors, setErrors] = useState<Errors>({});
  // E-018: số vừa gõ là của hội viên này
  const [known, setKnown] = useState<{ code: string; name: string } | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const full = count >= MAX_MEMBERS;
  const blocked = full || !writable;

  // Sau khi Modal đã mở (effect của hộp con chạy trước), và khi đổi tab
  useEffect(() => {
    (tab === "guest" ? nameRef : searchRef).current?.focus();
  }, [tab]);

  // Tìm sau 250 ms ngừng gõ
  const query = q.trim();
  useEffect(() => {
    if (!query) return;
    let live = true;
    const t = setTimeout(async () => {
      const res = await searchMembers(query);
      if (live) setFound(res.ok ? { q: query, hits: res.data, error: "" } : { q: query, hits: [], error: res.error.message });
    }, 250);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [query]);
  const result = found && found.q === query ? found : null;
  const canAdd = (m: MemberHit) => m.is_active && !inRoom.has(m.member_code);

  const set = (patch: Partial<typeof EMPTY>, clear: keyof Errors) => {
    setV((x) => ({ ...x, ...patch }));
    setErrors((x) => ({ ...x, [clear]: undefined, form: undefined }));
    if (clear === "phone") setKnown(null);
  };

  async function run(name: string, member: boolean, action: () => Promise<AddOutcome>) {
    if (sending.current || blocked) return;
    sending.current = true;
    setBusy(true);
    setErrors({});
    setStatus("");
    const r = await action();
    sending.current = false;
    setBusy(false);
    if (r.ok) {
      setV(EMPTY);
      setQ("");
      setKnown(null);
      setStatus(`Đã thêm ${name}`);
      (tab === "guest" ? nameRef : searchRef).current?.focus();
    } else if (r.error) {
      const placed = placeError(r.error, tierText, member);
      // "Thêm người này" (tab Khách mới) bị từ chối: câu của hội viên có sẵn, ngay dưới ô số điện thoại
      setErrors(member && tab === "guest" ? { phone: placed.member } : placed);
      const { member_code: code, full_name: fullName } = r.error.extra;
      setKnown(r.error.code === "E-018" && typeof code === "string" ? { code, name: String(fullName ?? code) } : null);
    } else setStatus(r.note);
  }

  function submitGuest(e: React.FormEvent) {
    e.preventDefault();
    const name = v.name.trim().replace(/\s+/g, " ");
    const phone = normalizePhone(v.phone);
    const bad: Errors = {};
    if (!name) bad.name = "Vui lòng nhập Họ tên.";
    if (!v.phone.trim()) bad.phone = "Vui lòng nhập Số điện thoại.";
    else if (!isValidPhone(phone)) bad.phone = "Số điện thoại không hợp lệ.";
    if (bad.name || bad.phone) return setErrors(bad);
    void run(name, false, () => onGuest({ full_name: name, phone, gender: (v.gender || null) as GuestInput["gender"], tier: (v.tier || null) as GuestInput["tier"] }));
  }

  const addMember = (code: string, name: string) => void run(name, true, () => onMember(code));
  /** Enter ở ô tìm: chỉ thêm khi kết quả đúng chữ đang gõ và chỉ có một người. */
  function submitSearch(e: React.FormEvent) {
    e.preventDefault();
    const only = result?.hits.length === 1 ? result.hits[0] : null;
    if (only && canAdd(only)) addMember(only.member_code, only.name);
  }

  const tabs = [...(canCreate ? [["guest", "Khách mới"] as const] : []), ...(canSearch ? [["member", "Hội viên có sẵn"] as const] : [])];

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
          {tab === "guest" ? (
            <Button type="submit" form={`${id}-guest`} loading={busy} disabled={blocked}>
              Thêm vào phòng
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
              onClick={() => {
                setTab(k);
                setErrors({});
                setStatus("");
              }}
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

      {tab === "guest" ? (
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
                known ? (
                  <span role="alert" className="flex flex-wrap items-center gap-2">
                    Số này là hội viên {known.name}
                    {/* Chữ về màu thường (đang nằm trong câu lỗi đỏ); viền làm vùng chạm hụt 2px nên nới thêm */}
                    <Button variant="secondary" type="button" disabled={busy || blocked} onClick={() => addMember(known.code, known.name)} className="text-foreground before:-inset-y-2">
                      Thêm người này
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
                aria-invalid={errors.phone || known ? true : undefined}
                aria-describedby={errors.phone || known ? fieldErrorId(`${id}-phone`) : undefined}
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
            <Field label="Trình độ" htmlFor={`${id}-tier`} error={errors.tier ? <span role="alert">{errors.tier}</span> : undefined}>
              <Dropdown id={`${id}-tier`} value={v.tier} onChange={(tier) => set({ tier }, "tier")} placeholder="Chưa xếp hạng" options={TIERS.map((x) => ({ value: x, label: x }))} className="max-sm:[&>button]:h-11 max-sm:[&>button]:text-sm" />
            </Field>
          </div>
          <p className="text-xs text-muted">Khách thành hội viên, đăng nhập bằng số điện thoại; mật khẩu ban đầu cũng là số đó.</p>
        </form>
      ) : (
        <form onSubmit={submitSearch} noValidate className="space-y-3">
          <Field label="Tìm hội viên theo tên, mã HV hoặc số điện thoại" htmlFor={`${id}-q`} error={errors.member ? <span role="alert">{errors.member}</span> : undefined}>
            <Input
              ref={searchRef}
              id={`${id}-q`}
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setErrors({});
              }}
              maxLength={50}
              autoComplete="off"
              aria-invalid={errors.member ? true : undefined}
              aria-describedby={errors.member ? fieldErrorId(`${id}-q`) : undefined}
            />
          </Field>
          {query && result?.error ? (
            <p role="alert" className="text-sm text-danger">
              {result.error}
            </p>
          ) : query && result && result.hits.length === 0 ? (
            <p role="status" className="text-sm text-muted">
              Không tìm thấy hội viên.{canCreate ? " Kiểm tra lại, hoặc nhập ở Khách mới." : " Kiểm tra lại tên, mã hoặc số."}
            </p>
          ) : null}
          {query && result && result.hits.length > 0 ? (
            <ul aria-label="Kết quả tìm hội viên" className="max-h-72 divide-y divide-border overflow-y-auto rounded-lg border border-border">
              {result.hits.map((m) => (
                <li key={m.ref} className="flex min-h-14 items-center gap-3 px-3 py-1.5">
                  <span className="min-w-0 flex-1">
                    <b className="block truncate text-sm">{m.name}</b>
                    <span className="block truncate text-xs text-muted tabular-nums">{[m.member_code, formatPhone(m.phone), m.tier ? `Hạng ${m.tier}` : null].filter(Boolean).join(" · ")}</span>
                  </span>
                  {canAdd(m) ? (
                    <Button type="button" aria-label={`Thêm ${m.name}`} disabled={busy || blocked} onClick={() => addMember(m.member_code, m.name)}>
                      Thêm
                    </Button>
                  ) : (
                    <span className="shrink-0 text-xs text-muted">{m.is_active ? "Đã ở trong phòng" : "Ngừng"}</span>
                  )}
                </li>
              ))}
            </ul>
          ) : null}
        </form>
      )}
    </Modal>
  );
}
