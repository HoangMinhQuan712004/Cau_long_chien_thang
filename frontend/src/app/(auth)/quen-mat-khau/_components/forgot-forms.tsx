"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { HotlineText } from "@/components/auth/hotline-text";
import { EMPTY_OTP, OtpForm } from "@/components/auth/otp-form";
import { PhoneForm } from "@/components/auth/phone-form";
import { TestOtpNotice } from "@/components/auth/test-otp-notice";
import { Alert } from "@/components/ui/alert";
import { useResetOnHide } from "@/hooks/use-reset-on-hide";
import type { Dictionary } from "@/i18n/dictionaries";
import {
  otpErrorText,
  RESET_CHANNEL_KEY,
  RESET_PHONE_KEY,
  RESET_RESEND_KEY,
  RESET_TEST_OTP_KEY,
  RESET_TOKEN_KEY,
  type ResetChannel,
  saveResetValue,
  useResetValue,
  verifyOtp,
} from "@/lib/api/auth";
import { isValidPhone, normalizePhone } from "@/lib/phone";
import { AuthTextLink } from "../../_components/auth-card";
import {
  CHANNEL_PARAM,
  parseChannel,
  rememberPhone,
  resumeCode,
  sendCode,
  withChannel,
} from "./reset-flow";

export type ForgotFormProps = {
  t: Dictionary["forgot"];
  /** SĐT sân (Cài đặt > Thông tin web), cho người không nhận được mã. */
  hotline: string;
};

const CHANNEL_HREF = "/quen-mat-khau/chon-cach";
const CODE_HREF = "/quen-mat-khau/xac-minh";

// Chưa có kênh gửi mã (E-AUTH-23), máy chủ không trả lời ⇒ không tự lấy lại mật khẩu được, chỉ còn gọi sân
const NEEDS_VENUE = new Set(["E-AUTH-23", "unavailable"]);

// Màn 1: nhập SĐT. Web gửi được qua hai kênh ⇒ sang màn chọn cách nhận mã; chỉ một kênh ⇒ gửi mã luôn, sang màn nhập mã
// (429 ngắn vẫn sang vì mã trước nằm ở chính kênh đó; phải chờ lâu hơn hạn mã thì ở lại, báo hết lượt).
// Câu chữ ở mọi màn giống hệt nhau cho mọi số: không để lộ số nào có tài khoản hay có email.
export function RequestForm({
  t,
  hotline,
  channels,
}: ForgotFormProps & {
  /** Kênh web đang gửi được; rỗng ⇒ không có kênh nào hoặc không đọc được: cứ gửi, backend trả lời. */
  channels: readonly ResetChannel[];
}) {
  const router = useRouter();
  const hasChoice = channels.length > 1;
  // `?sdt=` (từ trang Đăng ký: SĐT đã có tài khoản hội viên) ⇒ điền sẵn
  const params = useSearchParams();
  const presetPhone = normalizePhone(params.get("sdt") ?? "");
  const [phone, setPhone] = useState(isValidPhone(presetPhone) ? presetPhone : "");
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [needsVenue, setNeedsVenue] = useState(false);
  // Hết lượt xin mã nhưng mã đã xin vẫn còn hạn ⇒ cho vào nhập mã đó
  const [hasPrevious, setHasPrevious] = useState(false);
  function clear() {
    setError(null);
    setNeedsVenue(false);
    setHasPrevious(false);
  }
  useResetOnHide(() => {
    setIsPending(false);
    clear();
  });

  async function submit(value: string) {
    clear();
    const normalized = normalizePhone(value);
    if (!isValidPhone(normalized)) return setError(t.errors.invalid);
    if (hasChoice) {
      rememberPhone(normalized);
      // `?kenh=` (từ trang Tài khoản) ⇒ mang theo để màn sau chọn sẵn
      return router.push(withChannel(CHANNEL_HREF, parseChannel(params.get(CHANNEL_PARAM))));
    }
    setIsPending(true);
    const channel = channels[0] ?? null;
    const outcome = await sendCode(normalized, channel);
    if (outcome.kind === "sent") return router.push(CODE_HREF);
    if (outcome.kind === "wait" && !outcome.isLong) {
      resumeCode(normalized, channel ?? "email", outcome.until);
      return router.push(CODE_HREF);
    }
    setIsPending(false);
    setError(otpErrorText(t.errors, outcome.failure));
    setNeedsVenue(outcome.kind === "wait" || NEEDS_VENUE.has(outcome.failure.code));
    setHasPrevious(outcome.kind === "wait" && outcome.previous !== null);
  }

  return (
    <div className="flex flex-col gap-4">
      {error && <Alert variant="error">{error}</Alert>}
      {hasPrevious && (
        <AuthTextLink href={CODE_HREF}>
          <span className="font-semibold text-primary underline">{t.request.enterPrevious}</span>
        </AuthTextLink>
      )}
      {needsVenue && (
        <p className="text-ui text-muted">
          <HotlineText text={t.request.contact} hotline={hotline} />
        </p>
      )}
      <PhoneForm
        id="phone"
        t={{
          label: t.request.phoneLabel,
          placeholder: t.request.phonePlaceholder,
          submit: hasChoice ? t.request.next : t.request.submit,
          submitting: t.request.submitting,
        }}
        value={phone}
        onChange={setPhone}
        isPending={isPending}
        onSubmit={submit}
        onEmpty={() => setError(t.errors.phoneRequired)}
      >
        <AuthTextLink href="/dang-nhap">{t.backToLogin}</AuthTextLink>
      </PhoneForm>
    </div>
  );
}

// "0912345678" ⇒ "09•• ••• 678" (khoảng trắng không ngắt dòng)
export const maskPhone = (phone: string) => `${phone.slice(0, 2)}•• ••• ${phone.slice(-3)}`;

// Màn nhập mã 6 số ⇒ nhận reset_token ⇒ sang màn đặt mật khẩu mới. Chữ và "Gửi lại mã" theo kênh đã gửi mã.
export function VerifyForm({ t, hotline, hasChoice }: ForgotFormProps & { hasChoice: boolean }) {
  const router = useRouter();
  const phone = useResetValue(RESET_PHONE_KEY);
  const channel = useResetValue(RESET_CHANNEL_KEY) as ResetChannel | null | undefined;
  const storedResendAt = Number(useResetValue(RESET_RESEND_KEY)) || null;
  const storedTestOtp = useResetValue(RESET_TEST_OTP_KEY);
  // Mã thử của lần "Gửi lại mã" (state vì sessionStorage không báo thay đổi trong cùng tab)
  const [testOtp, setTestOtp] = useState<string | null | undefined>(undefined);
  // Mốc mới khi bấm "Gửi lại mã" (sessionStorage không báo thay đổi trong cùng tab)
  const [resendAt, setResendAt] = useState<number | null>(null);
  const [digits, setDigits] = useState(EMPTY_OTP);
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // Quay lại màn này có thể là mã mới ở kênh khác ⇒ quên hết của mã cũ, đọc lại từ sessionStorage
  useResetOnHide(() => {
    setIsPending(false);
    setError(null);
    setNotice(null);
    setDigits(EMPTY_OTP);
    setTestOtp(undefined);
    setResendAt(null);
  });

  // Vào thẳng màn này: chưa nhập SĐT ⇒ về màn 1; chưa xin mã ⇒ về màn chọn cách nhận mã (nếu có)
  useEffect(() => {
    if (phone === null || (channel === null && !hasChoice)) router.replace("/quen-mat-khau");
    else if (channel === null) router.replace(CHANNEL_HREF);
  }, [phone, channel, hasChoice, router]);

  async function verify(code: string) {
    if (!phone || isPending) return;
    setIsPending(true);
    setError(null);
    setNotice(null);
    const result = await verifyOtp(phone, code);
    if (result.ok) {
      saveResetValue(RESET_TOKEN_KEY, result.reset_token);
      router.push("/quen-mat-khau/dat-lai");
      return;
    }
    setIsPending(false);
    setError(otpErrorText(t.errors, result));
    setDigits(EMPTY_OTP);
  }

  async function resend() {
    if (!phone || !channel) return;
    setError(null);
    setNotice(null);
    const outcome = await sendCode(phone, channel);
    if (outcome.kind === "sent") {
      setResendAt(outcome.resendAt);
      setTestOtp(outcome.testOtp);
      setDigits(EMPTY_OTP);
      setNotice(t.verify[channel].resent);
      return;
    }
    setError(otpErrorText(t.errors, outcome.failure));
    if (outcome.kind === "wait") setResendAt(outcome.until);
  }

  const texts = channel ? t.verify[channel] : null;
  return (
    <div className="flex flex-col gap-4">
      {texts ? (
        <div className="flex flex-col gap-1.5 text-ui text-muted">
          <p>{texts.description.replace("{phone}", phone ? maskPhone(phone) : "…")}</p>
          <p>{texts.hint}</p>
        </div>
      ) : (
        // Máy chủ chưa biết kênh nào ⇒ giữ chỗ, không hiện nhầm chữ của kênh kia
        <div aria-hidden className="h-16 rounded-sm bg-background" />
      )}
      {error && <Alert variant="error">{error}</Alert>}
      {notice && <Alert variant="info">{notice}</Alert>}
      <TestOtpNotice code={testOtp === undefined ? storedTestOtp : testOtp} />
      <OtpForm
        t={t.verify}
        digits={digits}
        onDigitsChange={setDigits}
        onVerify={verify}
        onResend={resend}
        isPending={isPending}
        disabled={!phone}
        resendAt={resendAt ?? storedResendAt}
        changePhone={
          hasChoice ? (
            <AuthTextLink href={CHANNEL_HREF}>{t.verify.otherChannel}</AuthTextLink>
          ) : (
            <AuthTextLink href="/quen-mat-khau">{t.verify.changePhone}</AuthTextLink>
          )
        }
      />
      {texts && (
        <p className="border-t border-border pt-4 text-ui text-muted">
          <HotlineText text={texts.contact} hotline={hotline} />
        </p>
      )}
    </div>
  );
}
