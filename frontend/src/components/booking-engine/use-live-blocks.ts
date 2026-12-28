import { useState } from "react";
import { trimPastBlocks } from "@/lib/past-hours";
import type { Block } from "./block";

/**
 * Các khối đang đặt trong hộp thoại; phần vừa hết giờ (theo giờ server `nowMs`) tự bị cắt và gom vào `past` để báo.
 * `frozen` (đang gửi đơn) ⇒ chưa cắt: đơn đã gửi đi thì màn hình giữ đúng những gì đã gửi.
 */
export function useLiveBlocks(initial: Block[], date: string, nowMs: number, frozen: boolean) {
  const [blocks, setBlocks] = useState(initial);
  const [past, setPast] = useState<Block[]>([]);
  // Cắt ngay trong lúc vẽ (không qua effect) ⇒ không có lúc nào nút Đặt còn mang khối đã qua giờ
  const cut = frozen ? null : trimPastBlocks(blocks, date, nowMs);
  if (cut?.past.length) {
    setBlocks(cut.kept);
    setPast([...past, ...cut.past]);
  }
  return { blocks, setBlocks, past, clearPast: () => setPast([]) };
}
