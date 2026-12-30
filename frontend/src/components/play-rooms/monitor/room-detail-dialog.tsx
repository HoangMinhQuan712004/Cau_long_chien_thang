"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Avatar } from "@/components/member-area/avatar";
import { ActionMenu } from "@/components/ui/action-menu";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { usePolling } from "@/hooks/use-polling";
import { type ApiError, errorText, type WriteResult } from "@/lib/api/write";
import { cn } from "@/lib/cn";
import { toast } from "@/lib/feedback";
import { formatTime } from "@/lib/format";
import { type AddKit, type AddOutcome, AddPlayerDialog, type Placed } from "../add-player-dialog";
import { ConfirmDialog } from "../confirm-dialog";
import { addedMember, type SlotTarget } from "../lineup";
import { MatchBoard } from "../match-board";
import { ResultDialog } from "../room-dialogs";
import { FORMAT_LABEL, MAX_MEMBERS } from "../types";
import { type Saved, useLineup } from "../use-lineup";
import { hourRange, tierRangeText } from "../utils";
import { boardOf, hostNotReady, hostReady } from "./board";
import { memberError, MemberSearch } from "./member-search";
import { personMeta, personName, teamNames } from "./person";
import * as roomApi from "./requests";
import { Score } from "./score";
import { isLive, LIVE_LABEL, QUEUE_LABEL, STATUS_LABEL, STATUS_VARIANT } from "./status";
import type { MonitorAccess, MonitorMember, MonitorRoomDetail } from "./types";

// Chi tiết phòng (T-069 AC5): thành viên, mọi trận kèm tỉ số, bảng xếp hạng. Người có quyền điều khiển (mục 335) và phòng
// còn ghi được: thêm người, sân đấu như màn Host, mời ra, chuyển Host. Còn lại chỉ xem, không có nút ghi.

export type MonitorTarget = {
  id: number;
  courtName: string;
  /** Vừa mở phòng: có sẵn chi tiết, khỏi chờ tải. */
  detail?: MonitorRoomDetail;
};

type Props = {
  target: MonitorTarget | null;
  live: boolean;
  access: MonitorAccess;
  onClose: () => void;
  /** Vừa ghi xong: lưới tải lại. */
  onChanged: () => void;
};

type Dialog = null | { kind: "add"; target?: SlotTarget } | { kind: "result" | "account" } | { kind: "kick" | "transfer"; m: MonitorMember };

/** Lỗi khi Admin thêm khách mới: số của hội viên thì gợi ý thêm luôn người đó. */
function placeAdminError(e: ApiError, kit: AddKit, tierText: string | null, addMember: (code: string) => Promise<AddOutcome>): Placed | undefined {
  const name = String(e.extra.full_name ?? "khác");
  const code = e.extra.member_code;
  if (e.code === "E-MEM-1") return { phone: `Số này đã có hồ sơ khách tên ${name}. Kiểm tra lại họ tên hoặc số điện thoại.` };
  if (e.code === "E-MEM-10") return { phone: errorText(e) };
  if (e.code !== "E-018") return undefined;
  if (typeof code !== "string") return { phone: errorText(e) };
  // Người này bị từ chối: câu của hội viên có sẵn, ngay dưới ô số điện thoại
  const onPick = () => void kit.add(name, () => addMember(code), (err) => kit.place({ phone: memberError(err, tierText) }));
  return { offer: { text: `Số này là hội viên ${name}`, label: "Thêm người này", onPick } };
}

/** Đặt `key` theo phòng: bản nháp đội hình và hộp đang mở không lẫn sang phòng khác. */
export function RoomDetailDialog({ target, live, access, onClose, onChanged }: Props) {
  const [data, setData] = useState<{ id: number; detail: MonitorRoomDetail } | null>(() => (target?.detail ? { id: target.id, detail: target.detail } : null));
  const [dialog, setDialog] = useState<Dialog>(null);
  const [busy, setBusy] = useState(false);
  // Mốc giờ lúc tải gần nhất (so với giờ được bắt đầu trận, không đọc đồng hồ khi render)
  const [nowMs, setNowMs] = useState(0);
  const version = useRef(target?.detail?.version ?? 0);
  // Id người trong phòng ở đúng bản `version`, để biết ai là người vừa được thêm
  const memberIds = useRef<ReadonlySet<number>>(new Set(target?.detail?.members.map((m) => m.id)));
  const [error, setError] = useState<{ id: number; text: string } | null>(null);
  const seq = useRef(0);
  const id = target?.id;

  const show = useCallback((roomId: number, detail: MonitorRoomDetail) => {
    version.current = detail.version;
    memberIds.current = new Set(detail.members.map((m) => m.id));
    setNowMs(Date.now());
    setData({ id: roomId, detail });
    setError(null);
  }, []);
  const load = useCallback(async () => {
    if (id === undefined) return;
    const mine = ++seq.current;
    const res = await roomApi.getMonitorRoom(id);
    if (mine !== seq.current) return; // chỉ nhận kết quả của lần gọi mới nhất
    if (res.ok) show(id, res.data);
    else setError({ id, text: res.error.status === 404 ? "Không còn tìm thấy phòng này." : errorText(res.error) });
  }, [id, show]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- tải khi mở phòng khác
    void load();
  }, [load]);
  // Phòng hôm nay: tải lại cùng nhịp với lưới (10 giây)
  usePolling(() => {
    if (id !== undefined && live) void load();
  }, 10_000);

  const detail = data && data.id === id ? data.detail : null;
  // Tải lại hỏng một nhịp thì giữ nội dung đang có (đang nhập người, đang xếp đội)
  const err = error && error.id === id && !detail ? error.text : "";
  const room = detail?.room;
  const canControl = access.manage && Boolean(detail?.writable);
  const canAdd = access.createMember || access.searchMembers;
  const board = detail && access.manage ? boardOf(detail) : null;
  const cur = board?.current_match;
  const tierText = room ? tierRangeText({ min: room.min_tier, max: room.max_tier }) : null;

  // Host chưa làm Host được trong app ⇒ phòng đang ẩn với mọi hội viên. Chỉ tạo tài khoản cho Host là người đặt sân: số
  // của Host khác có thể do Host trước gõ vào, tạo ra thì Host trước đăng nhập được (mật khẩu ban đầu là chính số đó)
  const hostRow = detail?.members.find((m) => m.role === "host");
  const hostIssue = detail?.host_needs_account
    ? `Host chưa có tài khoản nên người chơi chưa thấy phòng trên điện thoại.${access.createMember ? "" : " Nhờ người có quyền Hội viên tạo tài khoản, hoặc chuyển Host."}`
    : detail?.host_without_account
      ? "Host chưa có tài khoản nên người chơi chưa thấy phòng trên điện thoại. Chuyển Host cho người đã có tài khoản."
      : hostRow?.member_code && !hostRow.can_be_host
        ? "Người chơi chưa thấy phòng trên điện thoại: số của Host đã có tài khoản web chưa xác minh (vào Hội viên → Đặt mật khẩu cho Host), hoặc Host đang Ngừng. Có thể chuyển Host cho người khác."
        : null;

  /** Gửi một lệnh ghi kèm version. Phòng vừa đổi / vừa đóng: tải lại, `error` null, `note` là câu báo. */
  async function send(fn: (roomId: number, v: number) => Promise<WriteResult<MonitorRoomDetail>>): Promise<{ ok: true; detail: MonitorRoomDetail } | { ok: false; error: ApiError | null; note: string; closed?: boolean }> {
    if (id === undefined) return { ok: false, error: null, note: "" };
    const res = await fn(id, version.current);
    if (res.ok) {
      seq.current++; // lượt tải đang chạy dở có thể mang bản cũ hơn
      show(id, res.data);
      onChanged();
      return { ok: true, detail: res.data };
    }
    if (res.error.code !== "E-ROOM-6" && res.error.code !== "E-ROOM-1") return { ok: false, error: res.error, note: "" };
    await load();
    onChanged();
    return { ok: false, error: null, note: res.error.message, closed: res.error.code === "E-ROOM-1" };
  }
  /** Thêm người trong hộp. Mở hộp từ một ô trên sân thì thêm xong là đóng hộp và đặt người đó vào ô. */
  const add = async (fn: Parameters<typeof send>[0]): Promise<AddOutcome> => {
    const before = memberIds.current;
    const slot = dialog?.kind === "add" ? dialog.target : undefined;
    const r = await send(fn);
    if (r.ok && slot) {
      const added = addedMember(before, r.detail.members);
      if (added !== null) lineup.placeNew(slot, added);
      // Hộp này có thể đã đóng và hộp khác đang gõ: chỉ đóng đúng hộp đã gửi
      setDialog((d) => (d?.kind === "add" && d.target === slot ? null : d));
    }
    return r.ok || r.error || r.closed ? r : { ...r, note: `${r.note} Bấm thêm lần nữa.` };
  };
  const addMember = (code: string) => add((i, v) => roomApi.addMember(i, code, v));
  /** Như `send` cho sân đấu và hộp xác nhận: phòng vừa đổi thì báo bằng toast. */
  async function save(fn: Parameters<typeof send>[0]): Promise<Saved & { detail?: MonitorRoomDetail }> {
    const r = await send(fn);
    if (r.ok) return { done: true, error: null, detail: r.detail };
    if (!r.error) toast(r.note, undefined, "info");
    return { done: false, error: r.error ? errorText(r.error) : null };
  }
  /** Nút ngoài hộp thoại: lỗi hiện bằng toast. */
  async function inline(fn: Parameters<typeof send>[0]) {
    if (busy) return;
    setBusy(true);
    const r = await save(fn);
    setBusy(false);
    if (r.error) toast(r.error, undefined, "error");
  }
  /** Nút trong hộp xác nhận: trả câu lỗi để hiện trong hộp; xong hoặc phòng vừa đổi thì đóng hộp. */
  async function confirm(fn: Parameters<typeof send>[0], done: [string, string]): Promise<string | null> {
    const r = await save(fn);
    if (r.error) return r.error;
    if (r.detail) toast(...done);
    setDialog(null);
    return null;
  }
  const lineup = useLineup({
    room: board,
    canControl,
    busy,
    setBusy,
    save: (a, b) => save((i, v) => roomApi.setLineup(i, a, b, v)),
    inDialog: true,
    onAddNew: canAdd ? (slot) => setDialog({ kind: "add", target: slot }) : undefined,
  });
  const dragTile = (m: MonitorMember) => {
    const row = board?.members.find((x) => x.id === m.id);
    return row && lineup.dragMember(row);
  };

  return (
    <>
      <Modal
        open={target !== null}
        onClose={onClose}
        size={canControl ? "xlarge" : "large"}
        full={access.manage}
        title={room ? `Phòng ${room.booking_code}` : "Chi tiết phòng"}
        subtitle={room && target ? `${target.courtName} · ${hourRange(room.start_at, room.end_at)}` : undefined}
      >
        {err ? (
          <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">
            {err}
          </p>
        ) : !detail || !room ? (
          <p className="py-8 text-center text-muted" aria-busy>
            Đang tải…
          </p>
        ) : (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <Badge variant={STATUS_VARIANT[room.status]}>{STATUS_LABEL[room.status]}</Badge>
              <span className="rounded-full bg-background px-2.5 py-0.5 text-xs ring-1 ring-border">{FORMAT_LABEL[room.format]}</span>
              <span className="rounded-full bg-background px-2.5 py-0.5 text-xs ring-1 ring-border">{tierText ?? "Không có hạng"}</span>
              <span className="text-muted">
                Host: <b className="font-semibold text-foreground">{personName(room.host)}</b>
              </span>
              {canControl && canAdd ? (
                <Button
                  className="ml-auto h-11 max-sm:w-full sm:h-10"
                  onClick={() => setDialog({ kind: "add" })}
                  disabled={detail.members.length >= MAX_MEMBERS}
                  title={detail.members.length >= MAX_MEMBERS ? `Phòng đã đủ ${MAX_MEMBERS} người.` : undefined}
                >
                  Thêm người chơi
                </Button>
              ) : null}
            </div>

            {canControl && hostIssue ? (
              <div role="note" className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg bg-accent-soft px-3 py-2.5 text-sm text-accent-fg">
                <p className="min-w-0 flex-1 basis-64">{hostIssue}</p>
                {detail.host_needs_account && access.createMember ? (
                  <Button className="h-11 max-sm:w-full sm:h-10" onClick={() => setDialog({ kind: "account" })}>
                    Tạo tài khoản cho Host
                  </Button>
                ) : null}
              </div>
            ) : null}

            {/* Có sân: từ xl sân bên trái, Thành viên bên phải, thấy cả hai lúc kéo người */}
            <div className={canControl ? "grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_22rem] xl:items-start" : undefined}>
              {canControl && board ? (
                <MatchBoard
                  room={board}
                  lineup={lineup}
                  canControl
                  stacked
                  busy={busy}
                  nowMs={nowMs}
                  onFormat={(f) => void inline((i, v) => roomApi.setFormat(i, f, v))}
                  onDraw={() => void inline((i, v) => roomApi.draw(i, v)).then(lineup.reset)}
                  onStart={() => void inline((i, v) => roomApi.startMatch(i, v))}
                  onFinish={() => setDialog({ kind: "result" })}
                />
              ) : null}

              <section aria-labelledby="mon-members" className="min-w-0">
                <h3 id="mon-members" className="text-sm font-bold">
                  Thành viên{" "}
                  <span className="font-normal text-muted tabular-nums">
                    ({detail.members.length}/{MAX_MEMBERS})
                  </span>
                </h3>
                {detail.members.length === 0 ? (
                  <p className="mt-2 text-sm text-muted">Phòng chưa có thành viên.</p>
                ) : (
                  <ul className={cn("mt-2 grid gap-2 sm:grid-cols-2", canControl && "select-none xl:grid-cols-1")}>
                    {detail.members.map((m) => (
                      <li
                        key={m.customer_id}
                        onPointerDown={dragTile(m)}
                        className={cn("flex min-w-0 items-center gap-3 rounded-lg border border-border px-3 py-2", dragTile(m) && "cursor-grab")}
                      >
                        <Avatar url={m.avatar_url} name={m.nickname || m.full_name} size={36} />
                        <span className="min-w-0 flex-1">
                          <b className="block truncate text-sm">{personName(m)}</b>
                          <span className="block truncate text-xs text-muted">{personMeta(m) || "Chưa có mã HV"}</span>
                        </span>
                        <span className="flex shrink-0 flex-col items-end gap-1">
                          {m.role === "host" ? <Badge variant="warning">Host</Badge> : null}
                          <Badge variant={m.queue_state === "playing" ? "success" : "neutral"}>{QUEUE_LABEL[m.queue_state]}</Badge>
                        </span>
                        {canControl && m.role !== "host" ? (
                          <ActionMenu
                            label={`Tùy chọn cho ${personName(m)}`}
                            items={[
                              ...(m.can_be_host ? [{ label: "Chuyển Host", onClick: () => setDialog({ kind: "transfer", m }) }] : []),
                              { label: "Mời ra", danger: true, onClick: () => setDialog({ kind: "kick", m }) },
                            ]}
                          />
                        ) : null}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>

            <section aria-labelledby="mon-matches">
              <h3 id="mon-matches" className="text-sm font-bold">
                Các trận <span className="font-normal text-muted tabular-nums">({detail.matches.length})</span>
              </h3>
              <div className="relative mt-2 overflow-x-auto rounded-lg border border-border">
                <table className="w-full min-w-[34rem] text-left text-sm">
                  <thead className="text-muted">
                    <tr className="border-b border-border">
                      <th className="px-3 py-2 font-medium">Trận</th>
                      <th className="px-3 py-2 font-medium">Đội A</th>
                      <th className="px-3 py-2 text-center font-medium">Tỉ số</th>
                      <th className="px-3 py-2 font-medium">Đội B</th>
                      <th className="px-3 py-2 font-medium">Giờ</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.matches.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-3 py-6 text-center text-muted">
                          Chưa có trận nào.
                        </td>
                      </tr>
                    ) : (
                      detail.matches.map((m) => (
                        <tr key={m.no} className="border-b border-border last:border-0">
                          <td className="px-3 py-2 font-semibold">#{m.no}</td>
                          <td className="px-3 py-2">{teamNames(m.team_a)}</td>
                          <td className="px-3 py-2 text-center">{isLive(m) ? <span className={cn("text-xs font-bold", m.status === "playing" ? "text-primary" : "text-muted")}>{LIVE_LABEL[m.status]}</span> : <Score m={m} />}</td>
                          <td className="px-3 py-2">{teamNames(m.team_b)}</td>
                          <td className="px-3 py-2 text-xs whitespace-nowrap text-muted tabular-nums">{m.ended_at ? formatTime(m.ended_at) : m.started_at ? `từ ${formatTime(m.started_at)}` : "–"}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            <section aria-labelledby="mon-ranking">
              <h3 id="mon-ranking" className="text-sm font-bold">
                Bảng xếp hạng phòng
              </h3>
              <div className="relative mt-2 overflow-x-auto rounded-lg border border-border">
                <table className="w-full min-w-[26rem] text-left text-sm">
                  <thead className="text-muted">
                    <tr className="border-b border-border">
                      <th className="px-3 py-2 font-medium">Hạng</th>
                      <th className="px-3 py-2 font-medium">Người chơi</th>
                      <th className="px-3 py-2 text-right font-medium">Thắng</th>
                      <th className="px-3 py-2 text-right font-medium">Thua</th>
                      <th className="px-3 py-2 text-right font-medium">Tỉ lệ</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.ranking.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-3 py-6 text-center text-muted">
                          Chưa có trận nào được lưu.
                        </td>
                      </tr>
                    ) : (
                      detail.ranking.map((r) => (
                        <tr key={r.customer_id} className="border-b border-border last:border-0">
                          <td className={cn("px-3 py-2 font-semibold tabular-nums", r.rank === 1 && "text-accent-fg")}>{r.rank}</td>
                          <td className="px-3 py-2">
                            <b className="block font-medium">{personName(r)}</b>
                            <span className="block text-xs text-muted">{personMeta(r)}</span>
                          </td>
                          <td className="px-3 py-2 text-right tabular-nums">{r.wins}</td>
                          <td className="px-3 py-2 text-right tabular-nums">{r.losses}</td>
                          <td className="px-3 py-2 text-right tabular-nums">{Math.round(r.win_rate * 100)}%</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        )}
      </Modal>

      {lineup.overlays}
      {dialog?.kind === "add" && detail ? (
        <AddPlayerDialog
          count={detail.members.length}
          writable={detail.writable}
          tierText={tierText}
          guest={
            access.createMember
              ? {
                  label: "Khách mới",
                  note: "Khách vào phòng ngay và có mã người chơi, chưa có tài khoản đăng nhập. Khách đăng ký bằng số này thì nhận lại lịch sử chơi.",
                  submit: (g) => add((i, v) => roomApi.addGuest(i, g, v)),
                  place: (e, kit) => placeAdminError(e, kit, tierText, addMember),
                }
              : null
          }
          other={
            access.searchMembers
              ? {
                  label: "Hội viên có sẵn",
                  render: (kit, inputRef) => (
                    <MemberSearch kit={kit} inputRef={inputRef} tierText={tierText} canCreate={access.createMember} onMember={addMember} inRoom={new Set(detail.members.flatMap((m) => (m.member_code ? [m.member_code] : [])))} />
                  ),
                }
              : null
          }
          onClose={() => setDialog(null)}
        />
      ) : null}
      {dialog?.kind === "result" && cur?.status === "playing" ? (
        <ResultDialog
          match={cur}
          onClose={() => setDialog(null)}
          onSave={(a, b) => confirm((i, v) => roomApi.saveResult(i, cur.no, a, b, v), [`Đã lưu trận #${cur.no}`, `Đội ${a > b ? "A" : "B"} thắng ${Math.max(a, b)} – ${Math.min(a, b)}`])}
        />
      ) : null}
      {dialog?.kind === "account" && room ? (
        <ConfirmDialog
          title={`Tạo tài khoản cho ${personName(room.host)}?`}
          body={`${personName(room.host)} sẽ thành hội viên; mật khẩu ban đầu là số điện thoại đã đặt sân, đăng nhập lần đầu phải đổi. Chỉ tạo khi khách đang ở quầy là chủ số này.`}
          confirmLabel="Tạo tài khoản"
          onClose={() => setDialog(null)}
          onConfirm={async () => {
            const r = await save(() => roomApi.openRoom(room.booking_code));
            if (r.error) return r.error;
            if (r.detail && hostReady(r.detail)) toast("Đã tạo tài khoản cho Host", personName(room.host));
            else if (r.detail) toast(...hostNotReady(r.detail), "info");
            setDialog(null);
            return null;
          }}
        />
      ) : null}
      {dialog?.kind === "kick" ? (
        <ConfirmDialog
          title={`Mời ${personName(dialog.m)} ra khỏi phòng?`}
          body="Kết quả các trận đã lưu vẫn giữ trong lịch sử và bảng xếp hạng."
          confirmLabel="Mời ra"
          danger
          onClose={() => setDialog(null)}
          onConfirm={() => confirm((i, v) => roomApi.kick(i, dialog.m.id, v), ["Đã mời ra khỏi phòng", personName(dialog.m)])}
        />
      ) : null}
      {dialog?.kind === "transfer" && room ? (
        <ConfirmDialog
          title={`Chuyển Host cho ${personName(dialog.m)}?`}
          body={`${personName(dialog.m)} sẽ tự điều khiển được phòng này trên điện thoại. ${personName(room.host)} trở thành thành viên thường.`}
          confirmLabel="Chuyển Host"
          onClose={() => setDialog(null)}
          onConfirm={() => confirm((i, v) => roomApi.transferHost(i, dialog.m.id, v), ["Đã chuyển Host", personName(dialog.m)])}
        />
      ) : null}
    </>
  );
}
