// Danh sách phát của màn hình TV (/tv): thứ tự video, chen kỷ lục mới, bỏ qua video hỏng. Chỉ logic, không đụng DOM.
// - Phát theo vòng, mới nhất trước. Danh sách đổi KHÔNG cắt video đang chạy; kỷ lục mới phát kế tiếp rồi vòng đi tiếp chỗ cũ.
// - Cả danh sách đều hỏng ⇒ nghỉ (`resting`) tới khi nơi gọi báo `rested`, không quay vòng dồn dập.

type Clip = { id: number; video?: { url: string } | null };

/** Một lượt phát; `turn` tăng mỗi lượt để tín hiệu đến muộn của lượt cũ bị bỏ qua. */
export type Track<T> = { turn: number; item: T };

export type Playlist<T> = {
  items: T[] | null; // null = chưa tải được lần nào
  track: Track<T> | null;
  resting: boolean;
  turn: number;
  anchor: { id: number; index: number } | null; // chỗ đang tới trong vòng (kỷ lục chen ngang không làm đổi)
  fresh: number[]; // kỷ lục mới chờ phát kế tiếp
  misses: number; // số video hỏng liên tiếp
};

export type PlaylistAction<T> = { type: "loaded"; items: T[] } | { type: "done" | "failed"; turn: number } | { type: "rested" };

export const initialPlaylist: Playlist<never> = { items: null, track: null, resting: false, turn: 0, anchor: null, fresh: [], misses: 0 };

function advance<T extends Clip>(s: Playlist<T>): Playlist<T> {
  const items = s.items ?? [];
  const n = items.length;
  if (n === 0) return { ...s, track: null, fresh: [] };
  const turn = s.turn + 1;
  const [freshId, ...fresh] = s.fresh;
  const jump = items.find((i) => i.id === freshId);
  if (jump) return { ...s, turn, fresh, track: { turn, item: jump } };

  const at = s.anchor ? items.findIndex((i) => i.id === s.anchor?.id) : -1;
  // Video ở chỗ đang tới đã bị gỡ ⇒ video sau nó dồn lên đúng vị trí đó
  let index = at >= 0 ? (at + 1) % n : (s.anchor?.index ?? 0) % n;
  if (n > 1 && items[index].id === s.track?.item.id) index = (index + 1) % n; // vừa phát chen ngang xong
  return { ...s, turn, anchor: { id: items[index].id, index }, track: { turn, item: items[index] } };
}

/** Id mới xuất hiện phía trên một video đã biết. Video cũ trượt lại vào cuối danh sách (trần 20) không tính là mới. */
function newIds(before: Clip[], items: Clip[]): number[] {
  const known = new Set(before.map((i) => i.id));
  const lastKnown = items.findLastIndex((i) => known.has(i.id));
  return items.slice(0, Math.max(0, lastKnown)).filter((i) => !known.has(i.id)).map((i) => i.id);
}

export function playlistReducer<T extends Clip>(s: Playlist<T>, a: PlaylistAction<T>): Playlist<T> {
  switch (a.type) {
    case "loaded": {
      const fresh = [...s.fresh, ...newIds(s.items ?? [], a.items)].filter((id) => a.items.some((i) => i.id === id));
      const next = { ...s, items: a.items, fresh };
      return next.track || next.resting ? next : advance(next);
    }
    case "done":
      return a.turn === s.track?.turn ? advance({ ...s, misses: 0 }) : s;
    case "failed": {
      if (a.turn !== s.track?.turn) return s;
      const misses = s.misses + 1;
      if (misses >= (s.items?.length ?? 0)) return { ...s, track: null, resting: true, misses: 0 };
      return advance({ ...s, misses });
    }
    case "rested":
      return s.resting ? advance({ ...s, resting: false }) : s;
  }
}

/** Danh sách chỉ có đúng video đang chạy ⇒ lặp tại chỗ, không dựng lại trình phát. */
export function loopsForever<T extends Clip>({ items, track }: Playlist<T>): boolean {
  return track !== null && items?.length === 1 && items[0].id === track.item.id && items[0].video?.url === track.item.video?.url;
}

const DAY_MS = 86_400_000;
const RELOAD_AT_UTC_MS = 21 * 3_600_000; // 04:00 giờ Việt Nam (UTC+7, không đổi giờ mùa)

/** Mốc (ms) 04:00 giờ Việt Nam kế tiếp, luôn sau `now`. */
export function nextReloadAt(now: number): number {
  const today = Math.floor(now / DAY_MS) * DAY_MS + RELOAD_AT_UTC_MS;
  return today > now ? today : today + DAY_MS;
}
