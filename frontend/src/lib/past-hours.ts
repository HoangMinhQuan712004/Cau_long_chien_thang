import { vnDate, vnMinutes } from "./format";

// Luật "giờ đã qua" dùng chung cho lưới, vùng chọn và các hộp đặt chỗ: khung đã KẾT THÚC thì không bán,
// khung đang diễn ra vẫn bán (cùng luật với backend). `nowMs` luôn là giờ server, không phải giờ máy.

export type HourSpan = { start_hour: number; end_hour: number };

/** Khung `hour`–`hour + 1` của ngày `date` (YYYY-MM-DD, giờ Việt Nam) đã kết thúc chưa. */
export function isPastHour(date: string, hour: number, nowMs: number): boolean {
  const nowIso = new Date(nowMs).toISOString();
  const today = vnDate(nowIso);
  return date < today || (date === today && (hour + 1) * 60 <= vnMinutes(nowIso));
}

/** Cắt phần đã qua ở đầu từng khối (16–22 lúc 17:01 → 17–22); khối qua hết thì bỏ. `past` = các phần bị cắt. */
export function trimPastBlocks<T extends HourSpan>(blocks: readonly T[], date: string, nowMs: number): { kept: T[]; past: T[] } {
  const kept: T[] = [];
  const past: T[] = [];
  for (const b of blocks) {
    let start = b.start_hour;
    while (start < b.end_hour && isPastHour(date, start, nowMs)) start += 1;
    if (start > b.start_hour) past.push({ ...b, end_hour: start });
    if (start === b.start_hour) kept.push(b);
    else if (start < b.end_hour) kept.push({ ...b, start_hour: start });
  }
  return { kept, past };
}

const hourText = (h: number) => `${String(h).padStart(2, "0")}:00`;

/** "Khung 16:00–17:00 đã qua nên được bỏ ra. {next}" – giờ trùng giữa các sân chỉ nêu một lần, giờ liền nhau gộp lại. */
export function pastNotice(past: readonly HourSpan[], next: string): string {
  const spans: HourSpan[] = [];
  for (const p of [...past].sort((a, b) => a.start_hour - b.start_hour)) {
    const last = spans.at(-1);
    if (last && p.start_hour <= last.end_hour) last.end_hour = Math.max(last.end_hour, p.end_hour);
    else spans.push({ start_hour: p.start_hour, end_hour: p.end_hour });
  }
  return `Khung ${spans.map((s) => `${hourText(s.start_hour)}–${hourText(s.end_hour)}`).join(", ")} đã qua nên được bỏ ra. ${next}`;
}
