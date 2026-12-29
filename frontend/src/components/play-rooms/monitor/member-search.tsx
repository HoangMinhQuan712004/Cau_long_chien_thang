"use client";

import { useEffect, useId, useState } from "react";
import { searchMembers } from "@/components/booking-engine/requests";
import type { MemberHit } from "@/components/booking-engine/types";
import { Button } from "@/components/ui/button";
import { Field, fieldErrorId } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { type ApiError, errorText } from "@/lib/api/write";
import { formatPhone } from "@/lib/phone";
import type { AddInputRef, AddKit, AddOutcome } from "../add-player-dialog";

/** Câu lỗi khi thêm hội viên có sẵn (không đổi được trình độ của họ ở đây). */
export const memberError = (e: ApiError, tierText: string | null) =>
  e.code === "E-ROOM-13" ? `Phòng chỉ nhận ${tierText ?? "đúng hạng"}. Xếp hạng cho hội viên này ở màn Hội viên trước.` : errorText(e);

type Props = {
  kit: AddKit;
  inputRef: AddInputRef;
  tierText: string | null;
  /** Mã HV đang ở trong phòng. */
  inRoom: ReadonlySet<string>;
  canCreate: boolean;
  onMember: (memberCode: string) => Promise<AddOutcome>;
};

/** Lựa chọn "Hội viên có sẵn" của Admin: tìm theo tên, mã, số điện thoại rồi thêm ngay. */
export function MemberSearch({ kit, inputRef, tierText, inRoom, canCreate, onMember }: Props) {
  const id = useId();
  const [q, setQ] = useState("");
  const [error, setError] = useState("");
  const [found, setFound] = useState<{ q: string; hits: MemberHit[]; error: string } | null>(null);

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

  async function add(m: MemberHit) {
    setError("");
    if (await kit.add(m.name, () => onMember(m.member_code), (e) => setError(memberError(e, tierText)))) setQ("");
  }
  /** Enter ở ô tìm: chỉ thêm khi kết quả đúng chữ đang gõ và chỉ có một người. */
  function submit(e: React.FormEvent) {
    e.preventDefault();
    const only = result?.hits.length === 1 ? result.hits[0] : null;
    if (only && canAdd(only)) void add(only);
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-3">
      <Field label="Tìm hội viên theo tên, mã HV hoặc số điện thoại" htmlFor={id} error={error ? <span role="alert">{error}</span> : undefined}>
        <Input
          ref={inputRef}
          id={id}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setError("");
          }}
          maxLength={50}
          autoComplete="off"
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? fieldErrorId(id) : undefined}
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
                <Button type="button" aria-label={`Thêm ${m.name}`} disabled={kit.busy || kit.blocked} onClick={() => void add(m)}>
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
  );
}
