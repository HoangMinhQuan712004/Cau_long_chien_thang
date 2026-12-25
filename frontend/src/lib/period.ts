// Bước qua các kỳ Tuần / Tháng / Năm. Chỉ logic ngày (YYYY-MM-DD), không đụng DOM.

/** Ngày đầu của kỳ cách kỳ chứa `date` đúng `dir` kỳ (-1: kỳ trước, 1: kỳ sau). Tính từ ngày đang nhắm tới chứ không từ kỳ
 * server đã trả, nên bấm liên tiếp lúc chưa tải xong vẫn đi đủ số kỳ. */
export function stepPeriod(period: "week" | "month" | "year", date: string, dir: -1 | 1): string {
  const d = new Date(`${date}T00:00:00Z`);
  if (period === "week") d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7) + 7 * dir);
  else if (period === "month") d.setUTCMonth(d.getUTCMonth() + dir, 1);
  else d.setUTCFullYear(d.getUTCFullYear() + dir, 0, 1);
  return d.toISOString().slice(0, 10);
}
