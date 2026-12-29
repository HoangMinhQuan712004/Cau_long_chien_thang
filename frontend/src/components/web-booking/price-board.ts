import type { PublicPrices } from "@/lib/api/server";

// Bảng giá ở màn Đặt sân: xếp giá theo khung giờ như bảng treo ở sân. Chỉ hàm thuần, không gọi API.

export type PriceBand = "offpeak" | "peak";
/** Khoảng [bắt đầu, kết thúc) tính bằng phút từ 0h. */
type Range = [number, number];
/** `ranges` null ⇒ chưa có lịch giờ cho ngày đó. */
export type HourRow = { band: PriceBand; ranges: Range[] | null };
type CourtType = PublicPrices["resource_types"][number];

const toMinutes = (hhmm: string) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5));

/** 420 ⇒ "7h", 1050 ⇒ "17h30". */
const hourText = (m: number) => `${Math.floor(m / 60)}h${m % 60 ? String(m % 60).padStart(2, "0") : ""}`;
export const rangeText = ([a, b]: Range) => `${hourText(a)} – ${hourText(b)}`;
export const hoursText = (ranges: Range[] | null) => ranges?.map(rangeText).join(", ") ?? "—";

/** Hàng giờ thường rồi hàng cao điểm. Giờ thường = giờ mở cửa trừ cao điểm; hàng không có giờ nào thì bỏ. */
export function hourRows(open: string | null, close: string | null, bands: string[][]): HourRow[] {
  if (!open || !close) return [{ band: "offpeak", ranges: null }, { band: "peak", ranges: null }];
  const start = toMinutes(open);
  const end = toMinutes(close);
  const offpeak: Range[] = [];
  const peak: Range[] = [];
  let at = start;
  const clipped = bands
    .map(([a, b]): Range => [Math.max(toMinutes(a), start), Math.min(toMinutes(b), end)])
    .filter(([a, b]) => a < b)
    .sort((x, y) => x[0] - y[0]);
  for (const [a, b] of clipped) {
    const last = peak.at(-1);
    if (last && a <= last[1]) last[1] = Math.max(last[1], b);
    else {
      if (a > at) offpeak.push([at, a]);
      peak.push([a, b]);
    }
    at = Math.max(at, b);
  }
  if (at < end) offpeak.push([at, end]);
  return [{ band: "offpeak" as const, ranges: offpeak }, { band: "peak" as const, ranges: peak }].filter((r) => r.ranges.length);
}

export type PriceTableData = {
  /** Các loại sân cùng giờ mở, giờ đóng và cao điểm. */
  types: CourtType[];
  rows: HourRow[];
  /** "5h – 22h"; null khi chưa có lịch giờ. */
  opening: string | null;
  /** Có loại mà các sân bên trong khác giờ nhau. */
  varies: boolean;
};

/** Loại sân cùng giờ chung một bảng; khác giờ thì tách bảng, để không ghi sai giờ của loại nào. */
export function priceTables({ resource_types, peak_bands }: Pick<PublicPrices, "resource_types" | "peak_bands">): PriceTableData[] {
  const tables = new Map<string, PriceTableData>();
  for (const t of resource_types) {
    const rows = hourRows(t.open_time, t.close_time, peak_bands.find((p) => p.resource_type_code === t.code)?.bands ?? []);
    const key = JSON.stringify([t.open_time, t.close_time, rows]);
    const table = tables.get(key);
    if (table) {
      table.types.push(t);
      table.varies ||= t.hours_vary;
    } else {
      const opening = t.open_time && t.close_time ? rangeText([toMinutes(t.open_time), toMinutes(t.close_time)]) : null;
      tables.set(key, { types: [t], rows, opening, varies: t.hours_vary });
    }
  }
  return [...tables.values()];
}
