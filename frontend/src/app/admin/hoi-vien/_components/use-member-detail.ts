"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api/client";
import type { MemberDetail } from "@/lib/api/server";

/** `notFound`: API trả 404 (hồ sơ đã bị xóa / mã không còn) ⇒ câu "Không tìm thấy hồ sơ." */
type DetailState = { status: "loading" } | { status: "error"; notFound?: boolean } | { status: "ok"; detail: MemberDetail };

/** Tải chi tiết một hồ sơ khi mở drawer / form (mỗi lần gọi backend ghi nhật ký xem ⇒ không tải trước). */
export function useMemberDetail(ref: string | null, initial?: MemberDetail, reloadKey = 0): DetailState {
  const [state, setState] = useState<{ ref: string; reloadKey: number; value: DetailState } | null>(null);

  useEffect(() => {
    if (!ref || initial) return;
    let isCancelled = false;
    api
      .GET("/api/v1/members/{ref}", { params: { path: { ref } } })
      .then(({ data, response }): DetailState =>
        data ? { status: "ok", detail: data } : { status: "error", notFound: response.status === 404 },
      )
      .catch((): DetailState => ({ status: "error" }))
      .then((value) => {
        if (!isCancelled) setState({ ref, reloadKey, value });
      });
    return () => {
      isCancelled = true;
    };
  }, [ref, initial, reloadKey]);

  if (initial) return { status: "ok", detail: initial };
  return state && state.ref === ref && state.reloadKey === reloadKey ? state.value : { status: "loading" };
}
