"use client";

import { useEffect, useId, useRef, useState } from "react";
import { EMPTY_OTP, OtpForm } from "@/components/auth/otp-form";
import { TestOtpNotice } from "@/components/auth/test-otp-notice";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, fieldErrorId } from "@/components/ui/field";
import { Modal } from "@/components/ui/modal";
import { PasswordInput } from "@/components/ui/password-input";
import { EMAIL_CODE_SECONDS, type OtpFailure, otpErrorText, otpResendAt, requestEmailVerify, verifyEmail } from "@/lib/api/auth";
import { formatWait } from "@/lib/format";

// Xác minh email hồ sơ: mật khẩu hiện tại ⇒ mã 6 số gửi tới email đang lưu ⇒ xong.
// Hỏi mật khẩu để người cầm máy đang đăng nhập không gắn được email của họ vào tài khoản.

const OTP_TEXTS = {
  otpLabel: "Mã xác minh",
  digitLabel: "Số thứ {n} của mã",
  submit: "Xác nhận",
  submitting: "Đang xác nhận…",
  resend: "Gửi lại mã",
  resendIn: "Gửi lại mã sau {time}",
};

const ERRORS = {
  otp_invalid: "Mã không đúng. Bạn còn {n} lần thử.",
  otp_rate_limited: "Bạn vừa yêu cầu mã. Có thể xin mã mới sau {time}.",
  otp_expired: "Mã đã hết hạn, nhập sai quá nhiều lần hoặc email trong hồ sơ đã đổi. Vui lòng bấm “Gửi lại mã”.",
  network: "Mất kết nối. Vui lòng kiểm tra mạng rồi thử lại.",
  unavailable: "Hệ thống đang bận, vui lòng thử lại sau ít phút.",
};

const WRONG_PASSWORD = "E-AUTH-28";
/** Nhập lại trong hộp cũng vô ích: hết phiên, không còn là hội viên, tài khoản chỉ dùng Google, hồ sơ không còn email /
 *  email đã xác minh hoặc đã đổi ở nơi khác ⇒ đóng hộp để màn hồ sơ tải lại và nói rõ. */
const LEAVE_CODES = new Set(["E-AUTH-1", "E-HV-8", "E-AUTH-35", "E-AUTH-36", "E-AUTH-37", "E-AUTH-39"]);

function errorTextOf(failure: OtpFailure): string {
  if (failure.code === "E-SEC-5") {
    return `Bạn đã thử quá nhiều lần. Vui lòng thử lại sau ${formatWait(failure.retryAfter ?? 600)}.`;
  }
  if (failure.code === "otp_rate_limited" && (failure.retryAfter ?? 0) > EMAIL_CODE_SECONDS) {
    return `Bạn đã xin mã quá nhiều lần. Vui lòng thử lại sau ${formatWait(failure.retryAfter ?? 0)}.`;
  }
  return otpErrorText(ERRORS, failure);
}

type StepsProps = {
  email: string;
  passwordRef: React.RefObject<HTMLInputElement | null>;
  onVerified: () => void;
  onLeave: (failure: OtpFailure) => void;
};

type Props = Omit<StepsProps, "passwordRef"> & { open: boolean; onClose: () => void };

export function EmailVerifyDialog({ open, onClose, ...steps }: Props) {
  const passwordRef = useRef<HTMLInputElement>(null);

  // showModal() đưa con trỏ vào nút Đóng; effect của cha chạy sau effect của Modal nên chuyển lại được về ô mật khẩu
  useEffect(() => {
    if (open) passwordRef.current?.focus();
  }, [open]);

  return (
    <Modal open={open} onClose={onClose} title="Xác minh email">
      {/* Modal gỡ nội dung khi đóng ⇒ mật khẩu và mã đang nhập không còn, mở lại là trống */}
      <EmailVerifySteps passwordRef={passwordRef} {...steps} />
    </Modal>
  );
}

function EmailVerifySteps({ email, passwordRef, onVerified, onLeave }: StepsProps) {
  const passwordId = useId();
  // Giữ tới khi đóng hộp: "Gửi lại mã" cũng cần mật khẩu
  const [password, setPassword] = useState("");
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [isSent, setIsSent] = useState(false);
  const [digits, setDigits] = useState(EMPTY_OTP);
  const [resendAt, setResendAt] = useState<number | null>(null);
  const [testOtp, setTestOtp] = useState<string | null>(null);
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Gửi / gửi lại mã; 429 E-AUTH-13 ngắn vẫn sang bước nhập mã vì mã trước còn dùng được, dài hơn hạn mã thì ở lại
  async function send() {
    if (isPending) return;
    if (!password) return setPasswordError("Vui lòng nhập mật khẩu hiện tại.");
    setIsPending(true);
    setError(null);
    setNotice(null);
    const result = await requestEmailVerify(password, email);
    setIsPending(false);
    if (!result.ok) {
      if (LEAVE_CODES.has(result.code)) return onLeave(result);
      if (result.code === WRONG_PASSWORD) {
        setIsSent(false);
        setPassword("");
        setPasswordError("Mật khẩu hiện tại không đúng.");
        passwordRef.current?.focus();
        return;
      }
      setError(errorTextOf(result));
    }
    const at = otpResendAt(result, EMAIL_CODE_SECONDS);
    if (at === null) return;
    setResendAt(at);
    setIsSent(true);
    if (!result.ok) return;
    setTestOtp(result.test_otp ?? null);
    setDigits(EMPTY_OTP);
    if (isSent) setNotice("Đã gửi mã mới. Mã cũ không dùng được nữa.");
  }

  async function verify(code: string) {
    if (isPending) return;
    setIsPending(true);
    setError(null);
    setNotice(null);
    const result = await verifyEmail(code);
    if (result.ok) return onVerified();
    setIsPending(false);
    if (LEAVE_CODES.has(result.code)) return onLeave(result);
    setError(errorTextOf(result));
    setDigits(EMPTY_OTP);
  }

  const address = <b className="font-semibold break-all text-foreground">{email}</b>;

  if (isSent) {
    return (
      <div className="flex flex-col gap-4">
        <p className="text-ui text-muted">
          Nhập mã đã gửi tới {address}. Mã dùng được trong 10 phút. Không thấy thư thì hãy xem cả mục Thư rác.
        </p>
        {error ? <Alert variant="error">{error}</Alert> : null}
        {notice ? <Alert variant="info">{notice}</Alert> : null}
        <TestOtpNotice code={testOtp} />
        <OtpForm
          t={OTP_TEXTS}
          digits={digits}
          onDigitsChange={setDigits}
          onVerify={verify}
          onResend={send}
          isPending={isPending}
          resendAt={resendAt}
          changePhone={null}
        />
      </div>
    );
  }

  return (
    <form
      noValidate
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        void send();
      }}
    >
      <p className="text-ui text-muted">Nhập mật khẩu hiện tại để nhận mã 6 số tại {address}.</p>
      {error ? <Alert variant="error">{error}</Alert> : null}
      <Field label="Mật khẩu hiện tại" htmlFor={passwordId} error={passwordError} required>
        <PasswordInput
          id={passwordId}
          ref={passwordRef}
          name="current-password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
            setPasswordError(null);
          }}
          readOnly={isPending}
          showLabel="Hiện mật khẩu"
          hideLabel="Ẩn mật khẩu"
          autoComplete="current-password"
          maxLength={128}
          required
          // Quay lại bước này từ bước nhập mã (lần mở hộp đầu tiên do EmailVerifyDialog đưa con trỏ vào)
          autoFocus
          aria-invalid={passwordError ? true : undefined}
          aria-describedby={passwordError ? fieldErrorId(passwordId) : undefined}
        />
      </Field>
      <Button type="submit" block loading={isPending}>
        {isPending ? "Đang gửi…" : "Gửi mã"}
      </Button>
    </form>
  );
}
