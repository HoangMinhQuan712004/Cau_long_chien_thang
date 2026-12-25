"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { HotlineText } from "@/components/auth/hotline-text";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useCountdown } from "@/hooks/use-countdown";
import { useResetOnHide } from "@/hooks/use-reset-on-hide";
import { otpErrorText, RESET_PHONE_KEY, type ResetChannel, useResetValue } from "@/lib/api/auth";
import { cn } from "@/lib/cn";
import { formatWait } from "@/lib/format";
import { AuthTextLink } from "../../_components/auth-card";
import { type ForgotFormProps, maskPhone } from "./forgot-forms";
import { CHANNEL_PARAM, CHANNELS, parseChannel, resumeCode, sendCode, withChannel } from "./reset-flow";

const CODE_HREF = "/quen-mat-khau/xac-minh";

// Màn 2 (chỉ khi web gửi được qua cả hai kênh): chọn nhận mã qua email hay SĐT ⇒ gửi mã ⇒ màn nhập mã.
// Hai lựa chọn giống hệt nhau cho mọi số: không cho biết số nào có tài khoản hay có email.
export function ChannelForm({ t, hotline }: ForgotFormProps) {
  const router = useRouter();
  const phone = useResetValue(RESET_PHONE_KEY);
  // Trang Tài khoản dẫn sang để xác minh SĐT ⇒ chọn sẵn Số điện thoại; còn lại mặc định Email
  const preset = parseChannel(useSearchParams().get(CHANNEL_PARAM));
  const [picked, setPicked] = useState<ResetChannel | null>(null);
  const channel = picked ?? preset ?? "email";
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Bị chặn gửi mã mới tới mốc này; `previous`: kênh của mã đã xin mà vẫn nhập được
  const [waitUntil, setWaitUntil] = useState<number | null>(null);
  const [previous, setPrevious] = useState<ResetChannel | null>(null);
  const remaining = useCountdown(waitUntil, () => setError(null));

  function clear() {
    setError(null);
    setWaitUntil(null);
    setPrevious(null);
  }
  useResetOnHide(() => {
    setIsPending(false);
    setPicked(null);
    clear();
  });

  // Vào thẳng màn này (chưa nhập SĐT) ⇒ về màn 1
  useEffect(() => {
    if (phone === null) router.replace("/quen-mat-khau");
  }, [phone, router]);

  async function send() {
    if (!phone || isPending || remaining > 0) return;
    setIsPending(true);
    clear();
    const outcome = await sendCode(phone, channel);
    if (outcome.kind === "sent") return router.push(CODE_HREF);
    if (outcome.kind === "wait" && !outcome.isLong && outcome.previous === channel) {
      resumeCode(phone, channel, outcome.until);
      return router.push(CODE_HREF);
    }
    setIsPending(false);
    if (outcome.kind === "failed") return setError(otpErrorText(t.errors, outcome.failure));
    // Mã trước ở kênh kia (hoặc không rõ ở đâu) ⇒ ở lại, không báo như đã gửi qua kênh vừa chọn
    const isSwitching = outcome.previous !== null && outcome.previous !== channel && !outcome.isLong;
    setWaitUntil(outcome.until);
    setPrevious(outcome.previous);
    setError(
      isSwitching && outcome.previous
        ? t.channel.switchWait
            .replace("{channel}", t.channel.options[outcome.previous].label)
            .replace("{time}", formatWait(outcome.failure.retryAfter ?? 60))
        : otpErrorText(t.errors, outcome.failure),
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
      {error && <Alert variant="error">{error}</Alert>}
      {previous && (
        <AuthTextLink href={CODE_HREF}>
          <span className="font-semibold text-primary underline">
            {t.channel.enterPrevious.replace("{channel}", t.channel.options[previous].label)}
          </span>
        </AuthTextLink>
      )}
      <fieldset className="flex flex-col gap-3" disabled={isPending}>
        <legend className="mb-1.5 text-label font-semibold text-muted">{t.channel.legend}</legend>
        {CHANNELS.map((c) => (
          <label
            key={c}
            className={cn(`
              flex cursor-pointer items-start gap-3 rounded-lg border border-border-strong
              bg-surface p-4 transition-colors
              has-checked:border-primary has-checked:bg-primary-softer
              has-disabled:cursor-not-allowed
            `)}
          >
            <input
              type="radio"
              name="channel"
              value={c}
              checked={channel === c}
              onChange={() => setPicked(c)}
              className="mt-0.5 size-4.5 shrink-0 cursor-[inherit] accent-sidebar focus-ring"
            />
            <span className="flex min-w-0 flex-col gap-0.5">
              <span className="text-ui font-semibold">{t.channel.options[c].label}</span>
              <span className="text-ui text-muted">
                {t.channel.options[c].hint.replace("{phone}", phone ? maskPhone(phone) : "…")}
              </span>
            </span>
          </label>
        ))}
      </fieldset>
      <Button type="submit" block loading={isPending} disabled={!phone || remaining > 0}>
        {isPending
          ? t.channel.submitting
          : remaining > 0
            ? t.channel.submitIn.replace("{time}", formatWait(remaining))
            : t.channel.submit}
      </Button>
      <AuthTextLink href={withChannel("/quen-mat-khau", preset)}>{t.channel.changePhone}</AuthTextLink>
      <p className="border-t border-border pt-4 text-ui text-muted">
        <HotlineText text={t.channel.contact} hotline={hotline} />
      </p>
    </form>
  );
}
