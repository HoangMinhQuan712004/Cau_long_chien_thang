import "client-only";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { toApiError, type ApiError } from "@/lib/api/write";

// Xem lại video của sân (module court_videos): kiểu sinh từ schema.d.ts

export type VideoDay = components["schemas"]["CourtVideoDay"];
export type CourtOfDay = components["schemas"]["CourtVideoCourt"];
export type CourtVideo = components["schemas"]["CourtVideoOut"];
export type VideoKind = "play" | "speed";

export type Read<T> = { ok: true; data: T } | { ok: false; error: ApiError };

async function read<T>(call: () => Promise<{ data?: T; error?: unknown; response: Response }>): Promise<Read<T>> {
  try {
    const { data, error, response } = await call();
    if (response.ok && data !== undefined) return { ok: true, data };
    return { ok: false, error: toApiError(error, response.status) };
  } catch {
    return { ok: false, error: { status: 0, code: "E-017", message: "Mất kết nối. Vui lòng thử lại.", extra: {} } };
  }
}

/** Các sân có video trong ngày (YYYY-MM-DD, giờ VN) và số clip từng khung 30 phút. */
export const getVideoDay = (day: string) => read<VideoDay>(() => api.GET("/api/v1/court-videos/days/{day}", { params: { path: { day } } }));

/** Trận đấu: theo thứ tự thời gian; cú đập: mới nhất trước. Không đưa `slot` = cả ngày. */
export const getCourtVideos = (q: { kind: VideoKind; court: string; date: string; slot?: string }) =>
  read<components["schemas"]["CourtVideoList"]>(() => api.GET("/api/v1/court-videos", { params: { query: q } }));
