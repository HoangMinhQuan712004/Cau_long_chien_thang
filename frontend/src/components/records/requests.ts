import "client-only";
import { api, looseApi } from "@/lib/api/client";
import { toApiError, type ApiError } from "@/lib/api/write";
import type { components } from "@/lib/api/schema";

// Video kỷ lục (T-046): kiểu sinh từ schema.d.ts.

export type Read<T> = { ok: true; data: T } | { ok: false; error: ApiError };

async function read<T>(call: () => Promise<{ data?: unknown; error?: unknown; response: Response }>): Promise<Read<T>> {
  try {
    const { data, error, response } = await call();
    if (response.ok && data !== undefined) return { ok: true, data: data as T };
    return { ok: false, error: toApiError(error, response.status) };
  } catch {
    return { ok: false, error: { status: 0, code: "E-017", message: "Mất kết nối. Vui lòng thử lại.", extra: {} } };
  }
}

const P = "/api/v1";
const idem = (key: string) => ({ "Idempotency-Key": key });

export type AdminSpeedRecord = components["schemas"]["AdminSpeedRecordRow"];
export type AdminSpeedRecordList = components["schemas"]["AdminSpeedRecordList"];

/** `from` / `to`: khoảng ngày đo YYYY-MM-DD theo giờ sân, gồm cả hai đầu (Admin, 21/11). */
export const getAdminSpeedRecords = (f: { has_video?: boolean; status?: RecordStatus; source?: RecordSource; page?: number; size?: number; from?: string; to?: string }) => {
  const query = Object.fromEntries(Object.entries(f).filter(([, v]) => v !== undefined));
  return read<AdminSpeedRecordList>(() => looseApi.GET(`${P}/admin/speed-records`, { params: { query } }));
};

export const sendRemoveRecordVideo = (key: string, id: number) => looseApi.DELETE(`${P}/admin/speed-records/{record_id}/video`, { params: { path: { record_id: id } }, headers: idem(key) });

/** Video ở màn hội viên "Video & kỷ lục": chỉ số đo có video, tối đa 60; tên theo quy tắc ẩn danh T-030. */
export type MemberRecordVideo = components["schemas"]["RecordVideoCard"];

// ---- T-048: dòng thời gian phá kỷ lục (kiểu sinh từ schema.d.ts). `date`: một ngày trong kỳ muốn xem, không đưa = hôm nay ----
export type RecordBreakItem = components["schemas"]["RecordBreakItem"];
export type RecordBreakList = components["schemas"]["RecordBreakList"];
export type LiveRecordBreak = components["schemas"]["LiveRecordBreak"];
export const getRecordBreaks = (period: VideoPeriod, date?: string) => read<RecordBreakList>(() => looseApi.GET(`${P}/member-area/record-breaks`, { params: { query: { period, ...(date ? { date } : {}) } } }));
/** Dòng của một cú ở kỳ rộng nhất mà nó phá (màn "Kỷ lục mới"); 404 khi không phá kỷ lục kỳ nào. */
export const getRecordBreak = (id: number) => read<LiveRecordBreak>(() => looseApi.GET(`${P}/member-area/record-breaks/{record_id}`, { params: { path: { record_id: id } } }));

// Màn hình TV (/tv?ma=…): không gửi cookie – TV luôn là khách lạ, chỉ cần `code` trong link
const readTv = <T,>(path: string, code: string, query: Record<string, string> = {}) =>
  read<T>(async () => {
    const response = await fetch(`${P}/tv/${path}?${new URLSearchParams({ ma: code, ...query })}`, { cache: "no-store", credentials: "omit", signal: AbortSignal.timeout(15_000) });
    const body = await response.json().catch(() => undefined);
    return response.ok ? { response, data: body } : { response, error: body };
  });
export const getTvRanking = (code: string, period: components["schemas"]["SpeedRanking"]["period"], date?: string) =>
  readTv<components["schemas"]["SpeedRanking"]>("ranking", code, { period, ...(date ? { date } : {}) });
export const getTvRecordBreak = (code: string, id: number) => readTv<LiveRecordBreak>(`record-breaks/${id}`, code);
/** Mã trong link sai hoặc đã đổi. */
export const TV_BAD_CODE = "E-TV-1";
/** Link màn hình TV cho Admin (kèm mã); chỉ API này trả mã. */
export const getTvLink = () => read<components["schemas"]["TvLink"]>(() => api.GET("/api/v1/admin/speed-records/tv-link"));
export type VideoPeriod = "week" | "month" | "year" | "all";
export const getMemberVideos = (period: VideoPeriod, date?: string) => read<components["schemas"]["RecordVideoList"]>(() => looseApi.GET(`${P}/member-area/record-videos`, { params: { query: { period, ...(date ? { date } : {}) } } }));

// ---- T-047: duyệt / xóa số đo (Admin). 25/11: bỏ nhập tay – số đo chỉ đến từ camera AI ----
export type AdminRecordRow = AdminSpeedRecord;
export type RecordSource = AdminRecordRow["source"];
export type RecordStatus = AdminRecordRow["status"];

export const sendAdminDeleteRecord = (key: string, id: number) => api.DELETE(`${P}/admin/speed-records/{record_id}`, { params: { path: { record_id: id } }, headers: idem(key) });

export const sendApproveRecord = (key: string, id: number) => api.POST(`${P}/admin/speed-records/{record_id}/approve`, { params: { path: { record_id: id } }, headers: idem(key) });

export const sendRejectRecord = (key: string, id: number, reason: string) => api.POST(`${P}/admin/speed-records/{record_id}/reject`, { params: { path: { record_id: id } }, body: { reason }, headers: idem(key) });

export const SOURCE_LABEL: Record<RecordSource, string> = { device: "Máy đo", admin: "Admin nhập", member: "Hội viên gửi" };
