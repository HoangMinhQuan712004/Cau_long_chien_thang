import type { BoardRoom } from "../types";
import type { MonitorPerson, MonitorRoomDetail } from "./types";

const shortName = (p: MonitorPerson) => p.nickname || p.full_name;

/** Host làm Host được trong app, tức phòng đang hiện với hội viên. */
export const hostReady = (d: MonitorRoomDetail) => d.members.some((m) => m.role === "host" && m.can_be_host);

/** Vừa tạo tài khoản / mở phòng mà Host vẫn chưa dùng được: số đó đã có tài khoản web cũ, sân không tự đổi mật khẩu. */
export const HOST_NOT_READY: [string, string] = ["Số này đã có tài khoản web chưa xác minh", "Vào Hội viên → Đặt mật khẩu cho Host."];

/** Chi tiết phòng của Admin → phần sân đấu dùng chung với màn Host. Người trong trận nối sang dòng thành viên bằng `customer_id`. */
export function boardOf(d: MonitorRoomDetail): BoardRoom {
  const rowId = new Map(d.members.map((m) => [m.customer_id, m.id]));
  const player = (p: MonitorPerson) => ({ member_id: rowId.get(p.customer_id) ?? null, display_name: shortName(p), avatar_url: p.avatar_url });
  const m = d.room.current_match;
  return {
    format: d.room.format,
    can_start_from: d.can_start_from,
    members: d.members.map((x) => ({ id: x.id, display_name: shortName(x), avatar_url: x.avatar_url, role: x.role, queue_state: x.queue_state })),
    current_match: m && m.status !== "finished" ? { no: m.no, format: m.format, status: m.status, started_at: m.started_at, team_a: m.team_a.map(player), team_b: m.team_b.map(player) } : null,
  };
}
