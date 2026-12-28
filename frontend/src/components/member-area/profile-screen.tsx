"use client";

import { useEffect, useId, useRef, useState } from "react";
import { BIRTH_MIN, TIERS } from "@/app/admin/hoi-vien/_components/member-params";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dropdown } from "@/components/ui/dropdown";
import { Input } from "@/components/ui/input";
import { RadioGroup } from "@/components/ui/radio-group";
import { useResetOnHide } from "@/hooks/use-reset-on-hide";
import type { OtpFailure } from "@/lib/api/auth";
import { errorText } from "@/lib/api/write";
import { cn } from "@/lib/cn";
import { formatDayMonthYear, todayVn } from "@/lib/format";
import { toast } from "@/lib/feedback";
import { Avatar } from "./avatar";
import { AvatarEditor } from "./avatar-editor";
import { EmailVerifyDialog } from "./email-verify-dialog";
import { useMember } from "./member-shell";
import { NetMesh } from "@/components/net-mesh";
import { deleteAvatar, getMe, putAvatar, putMe } from "./requests";
import { formatPhone, type MemberMe, type MeInput, NICKNAME_MAX } from "./types";

// /hoi-vien/ho-so (T-016 AC7–AC19): hero + hai thẻ; Lưu / Hủy mờ khi chưa sửa; lỗi dưới ô; E-006 / E-007 / E-010 / E-011.

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function ProfileScreen() {
  const { me, setMe } = useMember();
  const [loadError, setLoadError] = useState(false);

  async function reload() {
    const res = await getMe();
    if (res.ok) {
      setMe(res.data);
      setLoadError(false);
    } else if (res.error.status === 401) {
      window.location.replace(`/dang-nhap?next=${encodeURIComponent("/hoi-vien/ho-so")}&ly-do=het-han`);
    } else setLoadError(true);
  }

  return (
    <>
      <Hero me={me} />
      <div className="mx-auto max-w-6xl px-4 py-6 sm:py-8">
        {loadError ? (
          <div role="alert" className="rounded-card bg-surface p-8 text-center shadow-card">
            <p className="font-semibold">Không tải được hồ sơ. Vui lòng thử lại.</p>
            <Button className="mt-4" onClick={() => void reload()}>
              Thử lại
            </Button>
          </div>
        ) : (
          // Tải lại / lưu xong ⇒ phiên bản mới ⇒ dựng form mới từ bản đã lưu
          <ProfileForm key={me.version} base={me} onReload={reload} />
        )}
      </div>
    </>
  );
}

function Hero({ me }: { me: MemberMe }) {
  const { setMe } = useMember();
  const joined = `${me.joined_at.slice(5, 7)}/${me.joined_at.slice(0, 4)}`;

  return (
    <section aria-label="Thông tin hội viên" className="relative isolate overflow-hidden bg-appbar text-surface">
      {/* Nền mắt lưới mờ như banner Tổng quan (người dùng chốt 12/11) */}
      <NetMesh />
      <div className="relative mx-auto flex max-w-6xl items-center gap-4 px-4 py-8 sm:gap-6 sm:py-10">
        <AvatarEditor
          hasImage={Boolean(me.avatar_url)}
          upload={putAvatar}
          remove={deleteAvatar}
          // Chỉ đổi ảnh: không đụng phiên bản / các ô đang sửa
          onChange={(url) => setMe((m) => ({ ...m, avatar_url: url }))}
        >
          <Avatar url={me.avatar_url} name={me.short_name} size={96} className="ring-4 ring-surface/25" />
        </AvatarEditor>

        <div className="min-w-0">
          <h1 className="text-xl font-bold break-words sm:text-2xl">{me.full_name}</h1>
          {me.nickname ? <p className="mt-0.5 text-sm text-surface/80">“{me.nickname}”</p> : null}
          <p className="mt-1 text-sm text-surface/80">
            Mã hội viên {me.member_code} · tham gia {joined}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {me.tier ? <span className="rounded-full bg-surface/15 px-3 py-1 text-xs font-medium">Trình độ: {me.tier}</span> : null}
            {me.record_kmh !== null ? <span className="rounded-full bg-surface/15 px-3 py-1 text-xs font-medium">Kỷ lục {me.record_kmh} km/h</span> : null}
          </div>
        </div>
      </div>

    </section>
  );
}

// Hồ sơ chia hai khối Xem / Sửa (T-038): mặc định chế độ xem, "Sửa" ở tiêu đề từng khối, chỉ một khối sửa tại một thời điểm.
// Hạng (Trình độ): hội viên tự chọn khi Sửa khối Thông tin chơi (T-042, đảo phần khóa Hạng của T-038); NV / Admin vẫn sửa ở quản trị.
type Section = "personal" | "play";
type Gender = NonNullable<MemberMe["gender"]>;
type Values = { full_name: string; nickname: string; gender: Gender | ""; birth_date: string; email: string; tier: string; racket: string; show_on_records: boolean };
type Errors = { full_name?: string; nickname?: string; gender?: string; birth_date?: string; email?: string; racket?: string };

const GENDERS: Record<Gender, string> = { male: "Nam", female: "Nữ" };

const toValues = (m: MemberMe): Values => ({
  full_name: m.full_name,
  nickname: m.nickname ?? "",
  gender: m.gender ?? "",
  birth_date: m.birth_date ?? "",
  email: m.email ?? "",
  tier: m.tier ?? "",
  racket: m.racket ?? "",
  show_on_records: m.show_on_records,
});

/** Tên vợt sẽ lưu: cắt 2 đầu, gộp khoảng trắng (BE cũng chuẩn hóa như vậy); rỗng ⇒ null. */
const racketName = (v: Values): string | null => v.racket.trim().replace(/\s+/g, " ") || null;

const PENCIL = (
  <svg viewBox="0 0 20 20" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <path d="m13.5 3.5 3 3L7 16H4v-3zM12 5l3 3" />
  </svg>
);
const LOCK = (
  <svg viewBox="0 0 20 20" className="mr-2 size-4 text-muted" fill="none" stroke="currentColor" strokeWidth="1.6" aria-label="Đã khóa" role="img">
    <rect x="4" y="9" width="12" height="8" rx="2" />
    <path d="M7 9V6.5a3 3 0 0 1 6 0V9" />
  </svg>
);

function ProfileForm({ base, onReload }: { base: MemberMe; onReload: () => Promise<void> }) {
  const { setMe, setDirty, leave } = useMember();
  const ids = { name: useId(), nick: useId(), gender: useId(), birth: useId(), email: useId(), phone: useId(), tier: useId(), racket: useId(), show: useId() };
  const nameRef = useRef<HTMLInputElement>(null);
  const nickRef = useRef<HTMLInputElement>(null);
  const emailRef = useRef<HTMLInputElement>(null);
  const sending = useRef(false);
  const [editing, setEditing] = useState<Section | null>(null);
  const [v, setV] = useState<Values>(() => toValues(base));
  const [errors, setErrors] = useState<Errors>({});
  const [banner, setBanner] = useState("");
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState(false);
  const [reloading, setReloading] = useState(false);
  const [verifying, setVerifying] = useState(false);
  // Rời màn (Back) khi hộp đang mở: Next giữ màn ở trạng thái ẩn ⇒ đóng hộp để không giữ mật khẩu đang nhập
  useResetOnHide(() => setVerifying(false));
  const set = <K extends keyof Values>(k: K, val: Values[K]) => setV((s) => ({ ...s, [k]: val }));

  const saved = toValues(base);
  // Chỉ tính thay đổi của khối đang sửa
  const dirty =
    editing === "personal"
      ? v.full_name.trim() !== saved.full_name.trim() || v.nickname.trim() !== saved.nickname.trim() || v.gender !== saved.gender || v.birth_date !== saved.birth_date || v.email.trim() !== saved.email.trim()
      : editing === "play"
        ? v.tier !== saved.tier || racketName(v) !== racketName(saved) || v.show_on_records !== saved.show_on_records
        : false;

  // Báo khung (menu, logo, Đăng xuất) có thay đổi chưa lưu ⇒ hỏi E-007 trước khi rời
  useEffect(() => {
    setDirty(dirty);
    return () => setDirty(false);
  }, [dirty, setDirty]);

  function reset() {
    setV(toValues(base));
    setErrors({});
    setBanner("");
    setConflict(false);
  }

  /** Bấm "Sửa": đang có thay đổi chưa lưu ở khối kia thì hỏi xác nhận trước (E-007), đồng ý thì bỏ thay đổi đó. */
  function startEdit(next: Section) {
    if (editing === next) return;
    leave(() => {
      reset();
      setEditing(next);
    });
  }

  function cancel() {
    reset();
    setEditing(null);
  }

  function validate(): Errors {
    const e: Errors = {};
    if (editing === "personal") {
      if (!v.full_name.trim()) e.full_name = "Vui lòng nhập Họ tên.";
      const email = v.email.trim();
      if (email && (email.length > 254 || !EMAIL_RE.test(email))) e.email = "Email không hợp lệ.";
      if (v.birth_date && (v.birth_date < BIRTH_MIN || v.birth_date > todayVn())) e.birth_date = "Ngày sinh không hợp lệ.";
    }
    return e;
  }

  function focusFirst(e: Errors) {
    const first = (["full_name", "nickname", "gender", "birth_date", "email", "racket"] as const).find((k) => e[k]);
    if (first === "racket") document.getElementById(ids.racket)?.focus();
    else if (first === "full_name") nameRef.current?.focus();
    else if (first === "nickname") nickRef.current?.focus();
    else if (first === "gender") document.getElementsByName(ids.gender)[0]?.focus();
    else if (first === "birth_date") document.getElementById(ids.birth)?.focus();
    else if (first === "email") emailRef.current?.focus();
  }

  async function save(ev: React.FormEvent) {
    ev.preventDefault();
    if (!editing || !dirty || sending.current) return;
    setBanner("");
    const found = validate();
    setErrors(found);
    if (Object.keys(found).length) return focusFirst(found);

    // Khối không sửa giữ nguyên giá trị đã lưu; `tier` luôn là hạng hiện tại (BE bỏ qua, không bao giờ đổi qua đường này)
    const next = editing === "personal" ? { ...saved, full_name: v.full_name, nickname: v.nickname, gender: v.gender, birth_date: v.birth_date, email: v.email } : { ...saved, tier: v.tier, racket: v.racket, show_on_records: v.show_on_records };
    sending.current = true;
    setBusy(true);
    const res = await putMe({
      full_name: next.full_name.trim(),
      nickname: next.nickname.trim() || null,
      gender: next.gender || null,
      birth_date: next.birth_date || null,
      email: next.email.trim() || null,
      tier: (next.tier || null) as MeInput["tier"],
      racket: racketName(next),
      show_on_records: next.show_on_records,
      version: base.version,
    });
    sending.current = false;
    setBusy(false);

    if (!res.ok) {
      const { code, status } = res.error;
      if (code === "E-HV-12") return setConflict(true); // E-006
      if (status === 401 || code === "E-AUTH-1") {
        // E-010: hết phiên ⇒ đăng nhập lại, xong quay về Hồ sơ của tôi
        setDirty(false);
        window.location.replace(`/dang-nhap?next=${encodeURIComponent("/hoi-vien/ho-so")}&ly-do=het-han`);
        return;
      }
      if (code === "E-AUTH-25") {
        // Tài khoản do sân tạo chưa đổi mật khẩu ban đầu ⇒ đổi trước
        setDirty(false);
        window.location.replace("/doi-mat-khau");
        return;
      }
      if (code === "E-AUTH-30") {
        // Mật khẩu ban đầu hết hạn ⇒ dùng Quên mật khẩu
        setDirty(false);
        window.location.replace("/quen-mat-khau");
        return;
      }
      if (code === "E-HV-8" || status === 403) {
        setDirty(false);
        window.location.replace("/tai-khoan");
        return;
      }
      const list = (res.error.extra.fields as { field?: string; message?: string }[] | undefined) ?? [];
      const nextErrors: Errors = {};
      for (const f of list) {
        const k = f.field === "full_name" || f.field === "nickname" || f.field === "gender" || f.field === "birth_date" || f.field === "email" || f.field === "racket" ? f.field : null;
        if (k && f.message && !nextErrors[k]) nextErrors[k] = f.message;
      }
      if (!list.length && code === "E-HV-11") nextErrors.email = res.error.message;
      if (!list.length && code === "E-HV-10") nextErrors.email = res.error.message;
      setErrors(nextErrors);
      if (Object.keys(nextErrors).length) focusFirst(nextErrors);
      else setBanner(errorText(res.error));
      return;
    }
    toast("Đã lưu hồ sơ");
    // Hero + nút tài khoản cập nhật ngay; version mới ⇒ form dựng lại ở chế độ xem (muốn đổi tiếp thì bấm Sửa)
    setMe(res.data);
  }

  async function reloadNow() {
    setReloading(true);
    await onReload(); // version mới ⇒ ProfileForm được dựng lại; phần đang sửa bị bỏ (BR-013)
    setReloading(false);
  }

  /** Đọc lại hồ sơ sau khi xác minh (email có thể vừa đổi ở nơi khác); đọc hỏng thì tạm ghi theo kết quả vừa có. */
  async function refreshEmail(fallback: Partial<MemberMe>) {
    const res = await getMe();
    setMe((m) => (res.ok ? res.data : { ...m, ...fallback }));
  }

  function onEmailVerified() {
    setVerifying(false);
    toast("Đã xác minh email", "Khi quên mật khẩu, mã sẽ gửi tới email này");
    void refreshEmail({ email_verified: true, recovery_email_ready: true });
  }

  /** Lỗi mà hộp xác minh không tự xử lý được. */
  function onVerifyLeave({ code, message }: OtpFailure) {
    setVerifying(false);
    if (code === "E-AUTH-1") return window.location.replace(`/dang-nhap?next=${encodeURIComponent("/hoi-vien/ho-so")}&ly-do=het-han`);
    if (code === "E-HV-8") return window.location.replace("/tai-khoan");
    toast(message ?? "Hồ sơ vừa thay đổi, vui lòng xem lại", undefined, "info");
    void refreshEmail({});
  }

  const err = (k: keyof Errors) => (errors[k] ? { "aria-invalid": true as const, "aria-describedby": `${ids.name}-${k}-err` } : {});
  const showErr = (k: keyof Errors) =>
    errors[k] ? (
      <p id={`${ids.name}-${k}-err`} role="alert" className="text-xs text-danger">
        {errors[k]}
      </p>
    ) : null;
  const none = <span className="text-subtle">Chưa có</span>;
  const unset = <span className="text-subtle">Chưa cập nhật</span>;

  return (
    <div>
      {conflict ? (
        <div role="alert" className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-card border border-danger/40 bg-danger-soft p-4 text-sm text-danger">
          <span>Hồ sơ của bạn vừa được cập nhật ở nơi khác. Tải lại để xem bản mới nhất.</span>
          <Button type="button" variant="secondary" onClick={() => void reloadNow()} loading={reloading}>
            Tải lại
          </Button>
        </div>
      ) : null}
      {banner ? (
        <p role="alert" className="mb-4 rounded-card border border-danger/40 bg-danger-soft p-4 text-sm text-danger">
          {banner}
        </p>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2 lg:items-start lg:gap-6">
        <SectionCard id={`${ids.name}-t1`} title="Thông tin cá nhân" editing={editing === "personal"} onEdit={() => startEdit("personal")} onCancel={cancel} onSubmit={save} busy={busy} dirty={dirty}>
          {editing === "personal" ? (
            <div className="space-y-4">
              <Row label="Họ tên đầy đủ" htmlFor={ids.name} required>
                <Input id={ids.name} ref={nameRef} value={v.full_name} maxLength={100} autoComplete="name" onChange={(e) => set("full_name", e.target.value)} {...err("full_name")} />
                {showErr("full_name")}
              </Row>
              <div className="flex flex-col gap-1.5">
                <div className="flex items-baseline justify-between gap-2">
                  <label htmlFor={ids.nick} className="text-label font-semibold text-muted">
                    Biệt danh
                  </label>
                  <span className="text-xs text-subtle tabular-nums" aria-hidden>
                    {v.nickname.length}/{NICKNAME_MAX}
                  </span>
                </div>
                <Input
                  id={ids.nick}
                  ref={nickRef}
                  value={v.nickname}
                  maxLength={NICKNAME_MAX}
                  placeholder="Nhập biệt danh"
                  autoComplete="off"
                  aria-describedby={`${ids.nick}-hint`}
                  onChange={(e) => set("nickname", e.target.value)}
                  {...err("nickname")}
                />
                <p id={`${ids.nick}-hint`} className="text-xs text-subtle">
                  Hiện trên Video &amp; kỷ lục và phòng chơi thay cho họ tên.
                </p>
                {showErr("nickname")}
              </div>
              {/* Chỉ Nam / Nữ: chưa chọn thì không ô nào được chọn (không có lựa chọn "bỏ chọn") */}
              <div className="flex flex-col">
                <RadioGroup
                  name={ids.gender}
                  legend="Giới tính"
                  value={v.gender}
                  onChange={(g) => set("gender", g as Gender)}
                  options={(Object.keys(GENDERS) as Gender[]).map((g) => ({ value: g, label: GENDERS[g] }))}
                />
                {showErr("gender")}
              </div>
              <Row label="Ngày sinh" htmlFor={ids.birth}>
                <Input id={ids.birth} type="date" min={BIRTH_MIN} max={todayVn()} value={v.birth_date} onChange={(e) => set("birth_date", e.target.value)} {...err("birth_date")} />
                {showErr("birth_date")}
              </Row>
              <Row label="Email" htmlFor={ids.email}>
                <Input id={ids.email} ref={emailRef} type="text" inputMode="email" autoComplete="email" maxLength={254} value={v.email} onChange={(e) => set("email", e.target.value)} {...err("email")} />
                {showErr("email")}
                <EmailStatus me={base} editing onVerify={() => setVerifying(true)} />
              </Row>
              <Row label="Số điện thoại" htmlFor={ids.phone}>
                <Input id={ids.phone} value={formatPhone(base.phone)} readOnly aria-describedby={`${ids.phone}-hint`} endSlot={LOCK} />
                <p id={`${ids.phone}-hint`} className="text-xs text-subtle">
                  Muốn đổi số điện thoại, vui lòng liên hệ quầy.
                </p>
              </Row>
            </div>
          ) : (
            <dl className="space-y-4">
              <View label="Họ tên đầy đủ">{base.full_name}</View>
              <View label="Biệt danh">{base.nickname || none}</View>
              <View label="Giới tính">{base.gender ? GENDERS[base.gender] : unset}</View>
              <View label="Ngày sinh">{base.birth_date ? formatDayMonthYear(base.birth_date) : unset}</View>
              <View label="Email">
                {base.email ? <span className="break-all">{base.email}</span> : none}
                <EmailStatus me={base} editing={editing !== null} onVerify={() => setVerifying(true)} />
              </View>
              <View label="Số điện thoại" hint="Muốn đổi số điện thoại, vui lòng liên hệ quầy.">
                <span className="inline-flex items-center gap-1">
                  {formatPhone(base.phone)}
                  {LOCK}
                </span>
              </View>
            </dl>
          )}
        </SectionCard>

        <SectionCard id={`${ids.name}-t2`} title="Thông tin chơi" editing={editing === "play"} onEdit={() => startEdit("play")} onCancel={cancel} onSubmit={save} busy={busy} dirty={dirty}>
          <div className="space-y-4">
            {editing === "play" ? (
              <>
                <Row label="Trình độ (Hạng)" htmlFor={ids.tier}>
                  <Dropdown id={ids.tier} value={v.tier} onChange={(t) => set("tier", t)} placeholder="Chưa xếp hạng" options={TIERS.map((t) => ({ value: t, label: t }))} />
                </Row>
                <Row label="Vợt đang dùng" htmlFor={ids.racket}>
                  <Input id={ids.racket} value={v.racket} maxLength={100} autoComplete="off" placeholder="Ví dụ: Yonex Astrox 88D" onChange={(e) => set("racket", e.target.value)} {...err("racket")} />
                  {showErr("racket")}
                </Row>
                <div className="flex items-start justify-between gap-4 border-t border-border pt-4">
                  <div>
                    <label htmlFor={ids.show} className="text-sm font-semibold">
                      Hiện trên Video &amp; kỷ lục
                    </label>
                    <p id={`${ids.show}-hint`} className="mt-0.5 text-xs text-subtle">
                      Hiện tên, ảnh, trình độ, vợt và kỷ lục của bạn cho hội viên khác và trên màn hình TV tại sân
                    </p>
                  </div>
                  <Switch id={ids.show} describedBy={`${ids.show}-hint`} checked={v.show_on_records} onChange={(c) => set("show_on_records", c)} />
                </div>
              </>
            ) : (
              <dl className="space-y-4">
                <View label="Trình độ (Hạng)">{base.tier ?? "Chưa xếp hạng"}</View>
                <View label="Vợt đang dùng">{base.racket || none}</View>
                <View label="Hiện trên Video & kỷ lục" hint="Hiện tên, ảnh, trình độ, vợt và kỷ lục của bạn cho hội viên khác và trên màn hình TV tại sân">
                  <span className={cn("font-semibold", base.show_on_records ? "text-primary" : "text-muted")}>{base.show_on_records ? "Bật" : "Tắt"}</span>
                </View>
              </dl>
            )}
          </div>
        </SectionCard>
      </div>
      <EmailVerifyDialog open={verifying} onClose={() => setVerifying(false)} email={base.email ?? ""} onVerified={onEmailVerified} onLeave={onVerifyLeave} />
    </div>
  );
}

/** Nhãn đã / chưa xác minh của email **đang lưu** + nút Xác minh. Đang sửa dở (bất kỳ khối nào) thì nút khóa, kèm lý do.
 *  Web chưa gửi được email (`email_code_ready` = false) ⇒ chỉ còn nhãn, không mời xác minh. */
function EmailStatus({ me, editing, onVerify }: { me: MemberMe; editing: boolean; onVerify: () => void }) {
  // Tài khoản chỉ dùng Google không có mật khẩu để xác nhận ⇒ mã quên mật khẩu gửi thẳng tới email Google
  if (!me.has_password) {
    return me.recovery_email_ready && me.email_code_ready ? <p className="mt-1 text-xs text-subtle">Khi quên mật khẩu: Mã gửi tới email Google của bạn.</p> : null;
  }
  if (!me.email) {
    return editing && me.email_code_ready ? <p className="mt-1 text-xs text-subtle">Lưu email rồi bấm “Xác minh email” để nhận mã khi quên mật khẩu.</p> : null;
  }
  if (me.email_verified) {
    return (
      <div className="mt-1.5 flex flex-wrap items-center gap-2">
        <Badge variant="success">Đã xác minh</Badge>
        {editing ? <span className="text-xs text-subtle">Đổi email thì phải xác minh lại.</span> : null}
      </div>
    );
  }
  return (
    <div className="mt-1.5 flex flex-col items-start gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <Badge variant="warning">Chưa xác minh</Badge>
        {me.email_code_ready ? (
          <Button type="button" variant="secondary" onClick={onVerify} disabled={editing}>
            Xác minh email
          </Button>
        ) : null}
      </div>
      {me.email_code_ready ? (
        <p className="text-xs text-subtle">{editing ? "Lưu hoặc hủy phần đang sửa rồi mới xác minh được email." : "Xác minh để nhận mã khi quên mật khẩu."}</p>
      ) : null}
    </div>
  );
}

/** Khối hồ sơ: tiêu đề + nút "Sửa" (bút); khi sửa thì bọc form và có Hủy / Lưu ngay trong khối. */
function SectionCard({
  id,
  title,
  editing,
  onEdit,
  onCancel,
  onSubmit,
  busy,
  dirty,
  children,
}: {
  id: string;
  title: string;
  editing: boolean;
  onEdit: () => void;
  onCancel: () => void;
  onSubmit: (e: React.FormEvent) => void;
  busy: boolean;
  dirty: boolean;
  children: React.ReactNode;
}) {
  const body = (
    <>
      <div className="flex items-center justify-between gap-3">
        <h2 id={id} className="text-base font-bold">
          {title}
        </h2>
        {editing ? null : (
          <button type="button" onClick={onEdit} aria-label={`Sửa ${title.toLowerCase()}`} className="inline-flex h-11 items-center gap-1.5 rounded-lg px-3 text-sm font-semibold text-primary hover:bg-primary-softer focus-ring sm:h-9">
            {PENCIL}
            Sửa
          </button>
        )}
      </div>
      <div className="mt-4">{children}</div>
      {editing ? (
        <div className="mt-5 flex justify-end gap-3 border-t border-border pt-4">
          <Button type="button" variant="secondary" className="h-11 sm:h-10" onClick={onCancel} disabled={busy}>
            Hủy
          </Button>
          <Button type="submit" variant="cta" className="h-11 px-5 sm:h-10 sm:text-sm" disabled={!dirty} loading={busy}>
            {busy ? "Đang lưu…" : "Lưu"}
          </Button>
        </div>
      ) : null}
    </>
  );
  const cls = cn("rounded-card bg-surface p-5 shadow-card sm:p-6", editing && "ring-2 ring-primary/30");
  return editing ? (
    <form aria-labelledby={id} onSubmit={onSubmit} noValidate className={cls}>
      {body}
    </form>
  ) : (
    <section aria-labelledby={id} className={cls}>
      {body}
    </section>
  );
}

/** Một dòng ở chế độ xem: nhãn nhỏ + giá trị chữ (+ ghi chú). */
function View({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-label font-semibold text-muted">{label}</dt>
      <dd className="text-sm break-words">{children}</dd>
      {hint ? <p className="text-xs text-subtle">{hint}</p> : null}
    </div>
  );
}

function Row({ label, htmlFor, required, children }: { label: string; htmlFor: string; required?: boolean; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={htmlFor} className="text-label font-semibold text-muted">
        {label}
        {required ? <span className="text-danger"> *</span> : null}
      </label>
      {children}
    </div>
  );
}

function Switch({ id, checked, onChange, describedBy }: { id: string; checked: boolean; onChange: (c: boolean) => void; describedBy: string }) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      aria-describedby={describedBy}
      onClick={() => onChange(!checked)}
      className={cn("relative h-6 w-11 shrink-0 rounded-full transition-colors focus-ring", checked ? "bg-primary" : "bg-border-strong")}
    >
      <span className={cn("absolute top-0.5 left-0.5 size-5 rounded-full bg-surface shadow-card transition-transform", checked && "translate-x-5")} />
    </button>
  );
}
