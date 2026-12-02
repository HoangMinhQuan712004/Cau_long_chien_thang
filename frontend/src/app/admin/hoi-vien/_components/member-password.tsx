"use client";

import { useId, useRef, useState } from "react";
import { isConfirmed, NewPasswordFields } from "@/components/auth/new-password-fields";
import { isPasswordValid, type PasswordRulesTexts } from "@/components/auth/password-rules";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { InfoIcon } from "@/components/ui/icons";
import { Modal } from "@/components/ui/modal";
import type { Dictionary } from "@/i18n/dictionaries";
import { api, errorMessage } from "@/lib/api/client";
import { callMemberApi } from "@/lib/api/members";
import { newIdempotencyKey } from "@/lib/api/write";
import type { MemberDetail } from "@/lib/api/server";
import { toast } from "@/lib/feedback";

type Props = {
  detail: MemberDetail;
  onClose: () => void;
  t: Dictionary["members"];
  rules: PasswordRulesTexts;
};

/**
 * Admin đặt mật khẩu mới cho tài khoản web của hội viên (ngăn Chi tiết hội viên): mật khẩu mới + nhập lại (quy tắc như
 * Đổi mật khẩu). Chưa có tài khoản ⇒ BE tạo; hội viên Ngừng ⇒ tài khoản vẫn khóa. Mật khẩu không hiện lại sau khi đóng.
 */
export function MemberPasswordDialog({ detail, onClose, t, rules }: Props) {
  const p = t.password;
  const formId = useId();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  // Bấm lại cùng mật khẩu (vd mất mạng) dùng lại key ⇒ BE trả kết quả cũ, không ghi hai lần; đổi mật khẩu thì key mới
  const sent = useRef<{ key: string; password: string } | null>(null);
  const code = detail.member_code ?? detail.ref;
  const canSubmit = isPasswordValid(password) && isConfirmed(password, confirm) && !isPending;

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!canSubmit) return;
    if (sent.current?.password !== password) sent.current = { key: newIdempotencyKey(), password };
    const key = sent.current.key;
    setIsPending(true);
    setError(null);
    setPasswordError(null);
    const { data, error: apiError, response } = await callMemberApi(() =>
      api.POST("/api/v1/members/{code}/password", {
        params: { path: { code } },
        body: { password },
        headers: { "Idempotency-Key": key },
      }),
    );
    setIsPending(false);
    if (data) {
      const notes = [data.account_created ? p.accountCreated : null, data.account_active ? null : p.accountLocked];
      toast(p.done.replace("{code}", code), notes.filter(Boolean).join(" ") || undefined);
      onClose();
      return;
    }
    if (!response) return setError(t.errors.network);
    if (response.status === 403) return setError(t.errors.forbidden);
    // 422: mật khẩu chưa đạt quy tắc / trùng SĐT ⇒ câu của BE dưới ô mật khẩu
    if (response.status === 422) return setPasswordError(errorMessage(apiError, t.errors.unknown));
    setError(errorMessage(apiError, t.errors.unknown));
  }

  return (
    <Modal
      open
      sheet
      onClose={isPending ? () => {} : onClose}
      title={p.title}
      subtitle={p.subtitle.replace("{code}", code).replace("{name}", detail.full_name)}
      footer={
        <div className="grid w-full grid-cols-2 gap-2">
          <Button type="button" variant="secondary" block onClick={onClose} disabled={isPending}>
            {p.cancel}
          </Button>
          <Button type="submit" form={formId} block loading={isPending} disabled={!canSubmit}>
            {isPending ? p.submitting : p.submit}
          </Button>
        </div>
      }
    >
      <form id={formId} onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
        {error ? <Alert variant="error">{error}</Alert> : null}
        <NewPasswordFields
          password={password}
          confirm={confirm}
          onPassword={(value) => {
            setPassword(value);
            setPasswordError(null);
          }}
          onConfirm={setConfirm}
          isPending={isPending}
          passwordError={passwordError}
          t={p}
          rules={rules}
        />
        <p className="flex items-start gap-2 text-ui text-muted">
          <InfoIcon size={16} className="mt-0.5 shrink-0" />
          {p.signOutNote}
        </p>
      </form>
    </Modal>
  );
}
