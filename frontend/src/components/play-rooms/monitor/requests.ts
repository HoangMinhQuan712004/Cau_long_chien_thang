import "client-only";
import { api, looseApi } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { toApiError, write } from "@/lib/api/write";
import type { Read } from "@/components/member-area/requests";
import type { Format } from "../types";
import type { MonitorDay, MonitorRoomDetail } from "./types";

// Theo dõi sân (T-069) và điều khiển phòng (mục 335). Đọc: trình duyệt tự gửi If-None-Match nên ETag / 304 của API không cần xử lý riêng.

async function read<T>(call: () => Promise<{ data?: unknown; error?: unknown; response: Response }>): Promise<Read<T>> {
  try {
    const { data, error, response } = await call();
    if (response.ok && data !== undefined) return { ok: true, data: data as T };
    return { ok: false, error: toApiError(error, response.status) };
  } catch {
    return { ok: false, error: { status: 0, code: "E-017", message: "Mất kết nối. Vui lòng thử lại.", extra: {} } };
  }
}

export const getMonitorDay = (date: string) => read<MonitorDay>(() => api.GET("/api/v1/play-rooms/admin/day", { params: { query: { date } } }));
export const getMonitorRoom = (id: number) => read<MonitorRoomDetail>(() => api.GET("/api/v1/play-rooms/admin/rooms/{room_id}", { params: { path: { room_id: id } } }));

// ---- Ghi: cần `version` của phòng, trả chi tiết mới nhất. `write()` giữ nguyên Idempotency-Key khi tự thử lại.

const P = "/api/v1/play-rooms/admin";
export type GuestInput = Omit<components["schemas"]["AddGuestIn"], "version">;

const post = (path: string, body?: Record<string, unknown>) => write<MonitorRoomDetail>((key) => looseApi.POST(`${P}${path}`, { body, headers: { "Idempotency-Key": key } }));
const put = (path: string, body: Record<string, unknown>) => write<MonitorRoomDetail>((key) => looseApi.PUT(`${P}${path}`, { body, headers: { "Idempotency-Key": key } }));

/** KV-15: người đặt online thành hội viên và là Host của phòng mới. */
export const openRoom = (bookingCode: string) => post(`/bookings/${encodeURIComponent(bookingCode)}/room`);
export const addGuest = (id: number, guest: GuestInput, version: number) => post(`/rooms/${id}/guests`, { ...guest, version });
export const addMember = (id: number, member_code: string, version: number) => post(`/rooms/${id}/members`, { member_code, version });
export const kick = (id: number, memberId: number, version: number) => post(`/rooms/${id}/members/${memberId}/kick`, { version });
export const transferHost = (id: number, memberId: number, version: number) => post(`/rooms/${id}/members/${memberId}/transfer-host`, { version });
export const setFormat = (id: number, format: Format, version: number) => put(`/rooms/${id}/format`, { format, version });
export const draw = (id: number, version: number) => post(`/rooms/${id}/draw`, { version });
export const setLineup = (id: number, team_a: number[], team_b: number[], version: number) => put(`/rooms/${id}/lineup`, { team_a, team_b, version });
export const startMatch = (id: number, version: number) => post(`/rooms/${id}/start`, { version });
export const saveResult = (id: number, no: number, score_a: number, score_b: number, version: number) => post(`/rooms/${id}/matches/${no}/result`, { score_a, score_b, version });
