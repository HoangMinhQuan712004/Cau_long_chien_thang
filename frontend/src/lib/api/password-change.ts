import "client-only";
import { api, errorDetail, errorMessage } from "./client";

// Đổi mật khẩu lần đầu: hội viên còn mật khẩu = SĐT (T-015), Admin / nhân viên còn mật khẩu được giao

export type ChangePasswordResult = { ok: true } | { ok: false; status?: number; code?: string; message?: string };

// Cờ `must_change_password` còn bật ⇒ không cần mật khẩu hiện tại; thành công BE cấp lại cookie phiên
export const changeInitialPassword = (newPassword: string) =>
  send(() => api.POST("/api/v1/auth/password/change", { body: { new_password: newPassword } }));

/** Admin / nhân viên thay mật khẩu được giao; giữ phiên đang dùng. E-AUTH-2 ⇒ đã đổi rồi (vd ở tab khác). */
export const setFirstAdminPassword = (newPassword: string) =>
  send(() => api.POST("/api/v1/admin/account/first-password", { body: { new_password: newPassword } }));

async function send(request: () => Promise<{ error?: unknown; response: Response }>): Promise<ChangePasswordResult> {
  try {
    const { error, response } = await request();
    if (response.ok) return { ok: true };
    // 422: sai quy tắc / trùng SĐT / trùng mật khẩu cũ ⇒ câu của backend
    return { ok: false, status: response.status, code: errorDetail(error).code, message: errorMessage(error, "") || undefined };
  } catch {
    return { ok: false };
  }
}
