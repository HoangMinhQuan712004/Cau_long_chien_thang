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
  EMAIL_CODE_SECONDS,
  otpErrorText,
  otpResendAt,
  RESET_PHONE_KEY,
  RESET_RESEND_KEY,
  RESET_TEST_OTP_KEY,
  RESET_TOKEN_KEY,
  requestReset,
  saveResetValue,
  useResetValue,
  verifyOtp,
} from "@/lib/api/auth";
import { isValidPhone, normalizePhone } from "@/lib/phone";
import { AuthTextLink } from "../../_components/auth-card";

type ForgotTexts = Dictionary["forgot"];

type ForgotFormProps = {
  t: ForgotTexts;
  /** SĐT sân (Cài đặt > Thông tin web), cho người không nhận được mã. */
  hotline: string;
};

// Chưa có kênh gửi mã (E-AUTH-23), máy chủ không trả lời, hoặc hết lượt xin mã trong nhiều phút / nhiều giờ
// ⇒ không tự lấy lại mật khẩu ngay được, chỉ còn gọi sân
const NEEDS_VENUE = new Set(["E-AUTH-23", "unavailable", "otp_rate_limited"]);

// Màn 1: nhập SĐT ⇒ gửi mã qua email ⇒ sang màn nhập mã. 429 ngắn vẫn sang vì mã trước còn dùng được; phải chờ lâu hơn
// hạn mã thì ở lại, báo hết lượt.
// Câu chữ ở cả hai màn giống hệt nhau cho mọi số: không để lộ số nào có tài khoản hay có email.
// TODO(zalo-zns): web chỉ có kênh Zalo mà chưa có email thì câu "gửi tới email" sai, cần đổi theo kênh.
export function RequestForm({ t, hotline }: ForgotFormProps) {
  const router = useRouter();
  // `?sdt=` (từ trang Đăng ký: SĐT đã có tài khoản hội viên) ⇒ điền sẵn
  const presetPhone = normalizePhone(useSearchParams().get("sdt") ?? "");
  const [phone, setPhone] = useState(isValidPhone(presetPhone) ? presetPhone : "");
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [needsVenue, setNeedsVenue] = useState(false);
  useResetOnHide(() => {
    setIsPending(false);
    setError(null);
    setNeedsVenue(false);
  });

  async function send(value: string) {
    setIsPending(true);
    setError(null);
    setNeedsVenue(false);
    const result = await requestReset(value);
    const at = otpResendAt(result, EMAIL_CODE_SECONDS);
    if (at === null) {
      setIsPending(false);
      if (!result.ok) {
        setError(otpErrorText(t.errors, result));
        setNeedsVenue(NEEDS_VENUE.has(result.code));
      }
      return;
    }
    saveResetValue(RESET_PHONE_KEY, value);
    saveResetValue(RESET_TOKEN_KEY, null);
    saveResetValue(RESET_RESEND_KEY, String(at));
    saveResetValue(RESET_TEST_OTP_KEY, result.ok ? (result.test_otp ?? null) : null);
    router.push("/quen-mat-khau/xac-minh");
  }

  return (
    <div className="flex flex-col gap-4">
      {error && <Alert variant="error">{error}</Alert>}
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
          submit: t.request.submit,
          submitting: t.request.submitting,
        }}
        value={phone}
        onChange={setPhone}
        isPending={isPending}
        onSubmit={send}
        onEmpty={() => setError(t.errors.phoneRequired)}
      >
        <AuthTextLink href="/dang-nhap">{t.backToLogin}</AuthTextLink>
      </PhoneForm>
    </div>
  );
}

// "0912345678" ⇒ "09•• ••• 678" (khoảng trắng không ngắt dòng)
const maskPhone = (phone: string) => `${phone.slice(0, 2)}•• ••• ${phone.slice(-3)}`;

// Màn 2: nhập mã 6 số ⇒ nhận reset_token ⇒ sang màn đặt mật khẩu mới
export function VerifyForm({ t, hotline }: ForgotFormProps) {
  const router = useRouter();
  const phone = useResetValue(RESET_PHONE_KEY);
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
  useResetOnHide(() => {
    setIsPending(false);
    setError(null);
    setDigits(EMPTY_OTP);
  });

  // Vào thẳng màn này (chưa nhập SĐT) ⇒ về màn 1
  useEffect(() => {
    if (phone === null) router.replace("/quen-mat-khau");
  }, [phone, router]);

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
    if (!phone) return;
    setError(null);
    setNotice(null);
    const result = await requestReset(phone);
    if (!result.ok) setError(otpErrorText(t.errors, result));
    const at = otpResendAt(result, EMAIL_CODE_SECONDS);
    if (at === null) return;
    saveResetValue(RESET_RESEND_KEY, String(at));
    setResendAt(at);
    if (!result.ok) return;
    saveResetValue(RESET_TEST_OTP_KEY, result.test_otp ?? null);
    setTestOtp(result.test_otp ?? null);
    setDigits(EMPTY_OTP);
    setNotice(t.verify.resent);
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1.5 text-ui text-muted">
        <p>{t.verify.description.replace("{phone}", phone ? maskPhone(phone) : "…")}</p>
        <p>{t.verify.spamHint}</p>
      </div>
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
        changePhone={<AuthTextLink href="/quen-mat-khau">{t.verify.changePhone}</AuthTextLink>}
      />
      <p className="border-t border-border pt-4 text-ui text-muted">
        <HotlineText text={t.verify.noEmail} hotline={hotline} />
      </p>
    </div>
  );
}
