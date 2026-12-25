import "client-only";
import {
  EMAIL_CODE_SECONDS,
  type OtpFailure,
  readResetValue,
  requestReset,
  RESET_CHANNEL_KEY,
  RESET_PHONE_KEY,
  RESET_RESEND_KEY,
  RESET_SENT_KEY,
  RESET_TEST_OTP_KEY,
  RESET_TOKEN_KEY,
  type ResetChannel,
  saveResetValue,
} from "@/lib/api/auth";

// Nhớ mã đang chờ nhập thuộc số nào, kênh nào. Hai kênh dùng chung giới hạn gửi: đổi kênh quá sớm bị 429 trong khi mã
// trước nằm ở kênh KIA ⇒ chỉ được sang màn nhập mã với chữ của đúng kênh đã gửi mã đó.

export const CHANNELS: readonly ResetChannel[] = ["email", "phone"];

/** `?kenh=` trên đường dẫn: kênh chọn sẵn ở màn chọn cách nhận mã; giá trị lạ / không có ⇒ null (mặc định Email). */
export const CHANNEL_PARAM = "kenh";
export const parseChannel = (raw: string | null): ResetChannel | null =>
  CHANNELS.find((channel) => channel === raw) ?? null;

/** Gắn kênh chọn sẵn (nếu có) vào đường dẫn. */
export const withChannel = (href: string, channel: ResetChannel | null) =>
  channel ? `${href}?${CHANNEL_PARAM}=${channel}` : href;

/** Ghi SĐT của bước 1. Số khác lần trước ⇒ quên mã của số cũ. */
export function rememberPhone(phone: string) {
  if (readResetValue(RESET_PHONE_KEY) !== phone) {
    for (const key of [RESET_CHANNEL_KEY, RESET_SENT_KEY, RESET_RESEND_KEY, RESET_TEST_OTP_KEY]) {
      saveResetValue(key, null);
    }
  }
  saveResetValue(RESET_PHONE_KEY, phone);
  saveResetValue(RESET_TOKEN_KEY, null);
}

/** Kênh của mã mà tab này đã xin cho số `phone` và còn hạn; không có ⇒ null. */
function liveCodeChannel(phone: string): ResetChannel | null {
  const sentAt = Number(readResetValue(RESET_SENT_KEY));
  if (readResetValue(RESET_PHONE_KEY) !== phone || !sentAt) return null;
  if (Date.now() - sentAt >= EMAIL_CODE_SECONDS * 1000) return null;
  return readResetValue(RESET_CHANNEL_KEY) as ResetChannel | null;
}

export type SendOutcome =
  | { kind: "sent"; resendAt: number; testOtp: string | null }
  /** Chưa được gửi mã mới. `previous`: kênh của mã trước còn nhập được, null ⇒ tab này không biết mã trước ở đâu. */
  | { kind: "wait"; until: number; isLong: boolean; previous: ResetChannel | null; failure: OtpFailure }
  | { kind: "failed"; failure: OtpFailure };

/** Xin mã qua đúng `channel` (null ⇒ backend tự chọn, coi như email). Chỉ ghi nhớ kênh khi mã thật sự được gửi. */
export async function sendCode(phone: string, channel: ResetChannel | null): Promise<SendOutcome> {
  const result = await requestReset(phone, channel);
  if (result.ok) {
    const now = Date.now();
    const resendAt = now + result.resend_after * 1000;
    const testOtp = result.test_otp ?? null;
    rememberPhone(phone);
    saveResetValue(RESET_CHANNEL_KEY, channel ?? "email");
    saveResetValue(RESET_SENT_KEY, String(now));
    saveResetValue(RESET_RESEND_KEY, String(resendAt));
    saveResetValue(RESET_TEST_OTP_KEY, testOtp);
    return { kind: "sent", resendAt, testOtp };
  }
  if (result.code !== "otp_rate_limited") return { kind: "failed", failure: result };
  const wait = result.retryAfter ?? 60;
  return {
    kind: "wait",
    until: Date.now() + wait * 1000,
    isLong: wait > EMAIL_CODE_SECONDS,
    previous: liveCodeChannel(phone),
    failure: result,
  };
}

/** 429 ngắn và mã trước nằm ở chính `channel` ⇒ chuẩn bị sang màn nhập mã đó. */
export function resumeCode(phone: string, channel: ResetChannel, until: number) {
  if (liveCodeChannel(phone) === null) saveResetValue(RESET_TEST_OTP_KEY, null); // mã thử của lần đã hết hạn
  rememberPhone(phone);
  saveResetValue(RESET_CHANNEL_KEY, channel);
  saveResetValue(RESET_RESEND_KEY, String(until));
}
