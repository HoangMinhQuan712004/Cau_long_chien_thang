// Cú đập trên Bảng xếp hạng khi mở video: thẻ / cột thông tin cạnh video dựng từ chính dòng đó (XH-1..XH-4). Chỉ logic.
import type { components } from "@/lib/api/schema";
import type { RecordVideo } from "@/lib/video";

type Row = components["schemas"]["SpeedRankingRow"];
type Me = components["schemas"]["SpeedMe"];
type Break = components["schemas"]["RecordBreakItem"];

/** Phần của một cú đập mà thẻ / cột thông tin hiện ra – dòng phá kỷ lục hay dòng Bảng xếp hạng đều đủ.
 *  `is_current`: đội vương miện trên ảnh. `rank`: chỉ cú mở từ Bảng xếp hạng có (đổi chữ, xem dưới). */
export type CardItem = Pick<Break, "speed_kmh" | "measured_at" | "display_name" | "nickname" | "tier" | "avatar_url" | "racket" | "resource_name" | "is_me" | "is_current" | "play_stats"> & { rank?: number };

// XH-5: cú mở từ Bảng xếp hạng phần lớn không phải lần phá kỷ lục ⇒ không nói "kỷ lục"; `rank` không có = thẻ kỷ lục.
export const racketLabel = (rank?: number) => (rank === undefined ? "Vợt phá kỷ lục" : "Vợt");
/** Chữ đứng trước "· n km/h" trên khung video và nhãn góc trái. */
export const clipTag = (rank?: number) => (rank === undefined ? "Kỷ lục" : `Hạng ${rank}`);
/** Vương miện trong nhãn vàng. */
export const badgeCrown = (rank?: number) => rank === undefined || rank === 1;

/** Cú đập bấm trên bảng. */
export type RowClip = { name: string; speed: number; measuredAt: string; video: RecordVideo; rank: number; item: CardItem };
/** Cú đập đang mở trong popup: thêm nhãn "Hạng n <kỳ đang xem>", chốt lúc mở (bảng tải lại không đổi nhãn). */
export type Clip = RowClip & { label: string };

export function cardOf(row: Row | Me): CardItem {
  return {
    speed_kmh: row.speed_kmh,
    measured_at: row.measured_at,
    display_name: row.display_name,
    nickname: row.nickname === row.display_name ? null : row.nickname, // tên trên bảng đã là biệt danh thì không lặp
    tier: row.tier,
    avatar_url: row.avatar_url,
    racket: row.racket,
    resource_name: row.resource_name ?? null,
    is_me: "is_me" in row ? row.is_me : true, // khối "Hạng của tôi" không có cờ này
    is_current: row.rank === 1,
    play_stats: row.play_stats,
    rank: row.rank,
  };
}

export const clipOf = (row: Row | Me): RowClip | null =>
  row.video ? { name: row.display_name, speed: row.speed_kmh, measuredAt: row.measured_at, video: row.video, rank: row.rank, item: cardOf(row) } : null;
