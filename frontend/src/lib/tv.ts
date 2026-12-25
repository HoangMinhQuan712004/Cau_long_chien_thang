// Màn hình TV (/tv): khi nào mở / đổi màn "Kỷ lục mới", popup video mở từ bảng và lúc nó tự đóng, giờ tự tải lại hằng ngày.
// Chỉ logic, không đụng DOM.
// - Màn "Kỷ lục mới" mở ra thì popup video đang xem đóng lại (TV-20).
// - `record.new`: mở màn cho cú đó (đang chiếu cú khác thì đổi sang cú mới).
// - `record.video`: màn của cú đó đang mở thì đưa video vào. Đã đóng (video về muộn) thì mở lại để phát, nhưng chỉ với cú đo
//   trong LATE_CLIP_MS gần nhất, mỗi video tự mở một lần, và không chiếm màn của cú mới hơn. Tuổi tính từ lúc TV nhận
//   `record.new` (giờ máy TV sai cũng không sao); lỡ tin đó thì mới phải so giờ đo với giờ máy TV.
import type { Clip } from "@/components/member-area/ranking-parts";
import type { LiveEvent, LiveRecord } from "@/lib/live-records";
import type { RecordVideo } from "@/lib/video";

const LATE_CLIP_MS = 10 * 60_000;
const KEPT = 20; // số cú gần nhất còn nhớ

export type Cheer = {
  record: LiveRecord | null;
  /** Video đang xem trong popup, mở từ một dòng của bảng */
  clip: Clip | null;
  /** record_id đã đưa video lên màn */
  played: number[];
  /** Lúc TV nhận `record.new` của từng cú */
  announced: { id: number; at: number }[];
};
export type CheerAction = ({ type: "live"; now: number } & LiveEvent) | { type: "close" } | { type: "play"; clip: Clip } | { type: "closeClip" };

export const initialCheer: Cheer = { record: null, clip: null, played: [], announced: [] };

const show = (s: Cheer, record: LiveRecord): Cheer => ({
  ...s,
  record,
  clip: null,
  played: record.video ? [...s.played, record.record_id].slice(-KEPT) : s.played,
});

export function cheerReducer(s: Cheer, a: CheerAction): Cheer {
  if (a.type === "close") return s.record ? { ...s, record: null } : s;
  if (a.type === "play") return { ...s, clip: a.clip };
  if (a.type === "closeClip") return { ...s, clip: null };
  const { event, record, now } = a;
  const current = s.record;
  const same = current?.record_id === record.record_id;
  if (event === "record.new") return same ? s : show({ ...s, announced: [...s.announced, { id: record.record_id, at: now }].slice(-KEPT) }, record);
  if (!record.video) return s;
  if (same) return show(s, record);
  const at = Date.parse(record.measured_at);
  const since = s.announced.find((a) => a.id === record.record_id)?.at ?? at;
  const stale = s.played.includes(record.record_id) || now - since > LATE_CLIP_MS;
  return stale || (current && Date.parse(current.measured_at) > at) ? s : show(s, record);
}

const CLIP_IDLE_MS = 60_000;
const YT_IDLE_MS = 5 * 60_000; // YouTube trong iframe không báo tiến độ: không biết lúc phát xong

/** Popup video tự đóng khi `idleMs` (kể từ lần bấm hoặc lần video còn chạy gần nhất) đủ lâu: TV không đứng mãi ở một video. */
export const clipExpired = (kind: RecordVideo["kind"], idleMs: number) => idleMs >= (kind === "youtube" ? YT_IDLE_MS : CLIP_IDLE_MS);

/** Nhãn "Kỷ lục mới tháng 12/2026" tách ở chỗ được phép xuống hàng: trước "tháng" / "năm". */
export const labelParts = (label: string) => label.split(/ (?=(?:tháng|năm) \d)/);

const DAY_MS = 86_400_000;
const RELOAD_AT_UTC_MS = 21 * 3_600_000; // 04:00 giờ Việt Nam (UTC+7, không đổi giờ mùa)

/** Mốc (ms) 04:00 giờ Việt Nam kế tiếp, luôn sau `now`. */
export function nextReloadAt(now: number): number {
  const today = Math.floor(now / DAY_MS) * DAY_MS + RELOAD_AT_UTC_MS;
  return today > now ? today : today + DAY_MS;
}
