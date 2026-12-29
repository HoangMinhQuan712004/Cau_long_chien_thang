import type { CourtVideo } from "./requests";

// Nhiều clip phát nối tiếp trên một thanh thời gian: vị trí chung (giây) <-> clip thứ mấy, giây thứ mấy trong clip

export type Spot = { index: number; offset: number };

export const totalOf = (clips: readonly CourtVideo[]) => clips.reduce((sum, c) => sum + c.duration_s, 0);

/** Giây đầu của clip `index` trên thanh chung. */
export const startOf = (clips: readonly CourtVideo[], index: number) => totalOf(clips.slice(0, index));

export function spotAt(clips: readonly CourtVideo[], seconds: number): Spot {
  let left = Math.max(0, seconds);
  for (let index = 0; index < clips.length; index++) {
    if (left < clips[index].duration_s || index === clips.length - 1) return { index, offset: Math.min(left, clips[index].duration_s) };
    left -= clips[index].duration_s;
  }
  return { index: 0, offset: 0 };
}

const CLOCK = new Intl.DateTimeFormat("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });

/** Giờ thật (HH:MM:SS, giờ VN) ở giây `offset` của clip. */
export const clockAt = (clip: CourtVideo, offset = 0) => CLOCK.format(new Date(clip.start_at).getTime() + offset * 1000);

/** "18:30" -> "18:30–19:00". */
export function slotRange(slot: string): string {
  const end = Number(slot.slice(0, 2)) * 60 + Number(slot.slice(3)) + 30;
  return `${slot}–${String(Math.floor(end / 60)).padStart(2, "0")}:${String(end % 60).padStart(2, "0")}`;
}
