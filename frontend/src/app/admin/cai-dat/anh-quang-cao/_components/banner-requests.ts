import "client-only";
import type { Crop } from "@/components/member-area/types";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { type ApiError, toApiError, type WriteResult, write } from "@/lib/api/write";

// Lời gọi API màn Ảnh quảng cáo (quyền settings.site)

export type Banner = components["schemas"]["BannerOut"];
export type BannerList = components["schemas"]["BannerListOut"];
export type BannerValues = { description: string; link: string };

const ONE = "/api/v1/admin/site/banners/{banner_id}";
const at = (id: number) => ({ params: { path: { banner_id: id } } });
// Gửi nguyên FormData (trình duyệt tự đặt boundary)
const bodySerializer = (b: unknown) => b as FormData;

// Khung cắt tính bằng số thực nên lệch cỡ 1e-13 (0 thành -1e-13, 550 thành 549,999…): bù trước khi làm tròn xuống
const pixel = (v: number) => String(Math.max(0, Math.floor(v + 1e-6)));

/** Ảnh + khung cắt 2:1. Làm tròn xuống: làm tròn lên có thể vượt mép ảnh 1 px và bị server từ chối. */
export function wideCropForm(file: File, crop: Crop): FormData {
  const form = new FormData();
  form.set("file", file, file.name);
  form.set("crop_x", pixel(crop.x));
  form.set("crop_y", pixel(crop.y));
  form.set("crop_width", pixel(crop.size));
  return form;
}

/** null: không tải được. */
export async function listBanners(): Promise<BannerList | null> {
  try {
    return (await api.GET("/api/v1/admin/site/banners")).data ?? null;
  } catch {
    return null;
  }
}

/**
 * Thêm ảnh. Không dùng `write`: mất mạng thì nó tự gửi lại, mà lần đầu có thể đã thêm xong ⇒ trùng ảnh.
 * Lỗi mạng trả `status: 0`.
 */
export async function addBanner(file: File, crop: Crop, values: BannerValues, isActive: boolean): Promise<WriteResult<Banner>> {
  const form = wideCropForm(file, crop);
  form.set("description", values.description);
  form.set("link", values.link);
  form.set("is_active", String(isActive));
  try {
    const { data, error, response } = await api.POST("/api/v1/admin/site/banners", { body: form as never, bodySerializer });
    if (data) return { ok: true, data, status: response.status };
    return { ok: false, error: toApiError(error, response.status) };
  } catch {
    return { ok: false, error: { status: 0, message: "", extra: {} } };
  }
}

export const editBanner = (id: number, body: Partial<BannerValues> & { is_active?: boolean }): Promise<WriteResult<Banner>> =>
  write(() => api.PATCH(ONE, { ...at(id), body }));

export const replaceBannerImage = (id: number, file: File, crop: Crop): Promise<WriteResult<Banner>> =>
  write(() => api.PUT(`${ONE}/image`, { ...at(id), body: wideCropForm(file, crop) as never, bodySerializer }));

export const orderBanners = (ids: number[]): Promise<WriteResult<BannerList>> =>
  write(() => api.PUT("/api/v1/admin/site/banners/order", { body: { ids } }));

export const deleteBanner = (id: number): Promise<WriteResult<unknown>> => write(() => api.DELETE(ONE, at(id)));

/** Mất mạng / server lỗi giữa chừng: không biết lệnh đã chạy xong chưa. */
export const isUnsure = (e: ApiError) => e.status === 0 || e.status >= 500;
/** Danh sách đang hiện có thể đã cũ: ảnh không còn (404), máy khác vừa đổi / đã đủ ảnh (409), hoặc chưa rõ kết quả. */
export const isStale = (e: ApiError) => e.status === 404 || e.status === 409 || isUnsure(e);

/** Lỗi theo ô mô tả / link (422 kèm `fields`). */
export function fieldErrors(error: ApiError): Partial<BannerValues> {
  const list = (error.extra.fields as { field?: string; message?: string }[] | undefined) ?? [];
  const found = (name: keyof BannerValues) => list.find((f) => f.field === name)?.message;
  return { description: found("description"), link: found("link") };
}
