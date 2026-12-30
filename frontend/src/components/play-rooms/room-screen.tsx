"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Avatar } from "@/components/member-area/avatar";
import { LiveRecordTakeover } from "@/components/member-area/live-record-takeover";
import { PageBanner } from "@/components/member-area/page-banner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { UserPlusIcon } from "@/components/ui/icons";
import { errorText, type WriteResult } from "@/lib/api/write";
import { cn } from "@/lib/cn";
import { toast } from "@/lib/feedback";
import { type LiveRecord, useLiveRecords } from "@/lib/live-records";
import { usePolling } from "@/hooks/use-polling";
import { useLiveRooms } from "@/lib/live-rooms";
import { type AddOutcome, AddPlayerDialog } from "./add-player-dialog";
import { ConfirmDialog } from "./confirm-dialog";
import { JoinRequests } from "./join-requests";
import { addedMember, type SlotTarget } from "./lineup";
import { MatchBoard } from "./match-board";
import { InviteForm, ResultDialog } from "./room-dialogs";
import { RoomHistory } from "./room-history";
import { roomsApi } from "./requests";
import { MAX_MEMBERS, type RoomDetail, type RoomMember } from "./types";
import { useLineup } from "./use-lineup";
import { hourRange, joinBlockText, MATCHES_READY, tierRangeText } from "./utils";

// /hoi-vien/phong/[id] (T-017 AC8–AC20): sân vẽ, hàng chờ, nút theo vai, popup xác nhận, Lịch sử trận / Xếp hạng.

type Dialog = null | { kind: "kick" | "transfer"; m: RoomMember } | { kind: "add"; target?: SlotTarget } | { kind: "result" } | { kind: "leave" };

function Crown({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 20 20" className={cn("size-4 text-accent", className)} fill="currentColor" aria-hidden>
      <path d="m3 6 3.5 3L10 4l3.5 5L17 6l-1.5 9h-11z" />
    </svg>
  );
}

export function RoomScreen({ id, initialTab = "play" }: { id: number; initialTab?: "play" | "history" }) {
  const router = useRouter();
  const [room, setRoom] = useState<RoomDetail | null>(null);
  const [problem, setProblem] = useState<"" | "notfound" | "error">("");
  const [tab, setTab] = useState<"play" | "history">(initialTab);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [busy, setBusy] = useState(false);
  const versionRef = useRef(0);
  // Id người trong phòng ở đúng bản `versionRef`, để biết ai là người vừa được thêm
  const memberIds = useRef<ReadonlySet<number>>(new Set());
  // Kỷ lục mới đánh ở đúng sân của phòng ⇒ màn "Kỷ lục mới" toàn màn hình, video về thì phát video (người dùng 27/11).
  // So theo tên sân: tin trực tiếp và phòng cùng lấy tên từ danh mục sân, tên sân không trùng.
  const [cheer, setCheer] = useState<LiveRecord | null>(null);
  const closeCheer = useCallback(() => setCheer(null), []);
  const courtName = room?.resource_name ?? null;
  useLiveRecords((e) => {
    if (!courtName || e.record.resource_name !== courtName) return;
    if (e.event === "record.new") setCheer(e.record);
    else setCheer((c) => (c && c.record_id === e.record.record_id ? e.record : c));
  });
  // Số trận đã lưu, hiện ở tab "Lịch sử trận đấu (n)" (T-032 AC5)
  const [matchTotal, setMatchTotal] = useState<number | null>(null);
  // Mốc thời gian lúc tải gần nhất (để so với giờ cho phép bắt đầu trận, không đọc đồng hồ khi render)
  const [nowMs, setNowMs] = useState(0);

  const apply = useCallback(
    (res: Awaited<ReturnType<typeof roomsApi.getRoom>>) => {
      if (res.ok) {
        versionRef.current = res.data.version;
        memberIds.current = new Set(res.data.members.map((m) => m.id));
        setNowMs(Date.now());
        setRoom(res.data);
        setProblem("");
      } else if (res.error.status === 401) {
        window.location.replace(`/dang-nhap?next=${encodeURIComponent(`/hoi-vien/phong/${id}`)}&ly-do=het-han`);
      } else if (res.error.status === 404 || res.error.status === 403) setProblem("notfound");
      else setProblem((p) => p || "error");
    },
    [id],
  );
  const load = useCallback(async () => apply(await roomsApi.getRoom(id)), [apply, id]);

  useEffect(() => {
    let cancelled = false;
    void roomsApi.getRoom(id).then((res) => !cancelled && apply(res));
    return () => {
      cancelled = true;
    };
  }, [id, apply]);
  // Có người xin vào / Host duyệt / đổi đội hình... ⇒ server báo ngay qua websocket, tải lại tức thì.
  // Polling chỉ còn là lưới an toàn khi mất kết nối.
  const live = useLiveRooms((roomId) => {
    if (roomId === null || roomId === id) void load();
  });
  usePolling(() => void load(), live ? 30_000 : 5000);
  const roomVersion = room?.version;
  useEffect(() => {
    let off = false;
    void roomsApi.listMatches(id, "all").then((r) => !off && r.ok && setMatchTotal(r.data.total));
    return () => {
      off = true;
    };
  }, [id, roomVersion]);

  /**
   * Gửi một lệnh ghi kèm version phòng. Phòng vừa đổi (E-ROOM-6) / đã đóng (E-ROOM-1): báo, tải lại, coi như xong.
   * Trả `{ done }` (true khi lệnh thật sự được áp dụng) và `error` để hiện trong hộp thoại.
   */
  async function write(fn: (version: number) => Promise<WriteResult<unknown>>): Promise<{ done: boolean; error: string | null }> {
    const res = await fn(versionRef.current);
    if (!res.ok) {
      const code = res.error.code;
      if (code === "E-ROOM-6" || code === "E-ROOM-1") {
        toast(res.error.message, undefined, "info");
        await load();
        return { done: false, error: null };
      }
      return { done: false, error: errorText(res.error) };
    }
    await load();
    return { done: true, error: null };
  }

  /**
   * Thêm khách trong hộp: phòng vừa đổi thì báo ngay trong hộp và giữ chữ đang gõ, không dùng toast. Mở hộp từ một ô trên
   * sân (`target`) thì thêm xong là đóng hộp và đặt người đó vào ô.
   */
  async function addGuest(guest: Parameters<typeof roomsApi.addGuest>[1], target?: SlotTarget): Promise<AddOutcome> {
    const before = memberIds.current;
    const res = await roomsApi.addGuest(id, guest, versionRef.current);
    const code = res.ok ? null : res.error.code;
    if (res.ok || code === "E-ROOM-6" || code === "E-ROOM-1") await load();
    if (res.ok) {
      const added = addedMember(before, res.data.members);
      if (target) {
        if (added !== null) lineup.placeNew(target, added);
        // Hộp này có thể đã đóng và hộp khác đang gõ: chỉ đóng đúng hộp đã gửi
        setDialog((d) => (d?.kind === "add" && d.target === target ? null : d));
      }
      return { ok: true };
    }
    if (code === "E-ROOM-6") return { ok: false, error: null, note: `${res.error.message} Bấm thêm lần nữa.` };
    return { ok: false, error: code === "E-ROOM-1" ? null : res.error, note: res.error.message };
  }

  /** Nút nằm ngoài hộp thoại: lỗi hiện bằng toast. */
  async function inline(fn: (version: number) => Promise<WriteResult<unknown>>, ok?: [string, string?]) {
    if (busy) return;
    setBusy(true);
    const r = await write(fn);
    setBusy(false);
    if (r.error) toast(r.error, undefined, "error");
    else if (r.done && ok) toast(ok[0], ok[1]);
  }

  const lineup = useLineup({
    room,
    canControl: room?.my_role === "host" && room.status === "open" && !room.is_hidden,
    onAddNew: (target) => setDialog({ kind: "add", target }),
    busy,
    setBusy,
    save: (a, b) => write((v) => roomsApi.setLineup(id, a, b, v)),
  });

  if (problem === "notfound" || (problem === "error" && !room)) {
    return (
      <div className="mx-auto max-w-md px-4 py-20 text-center" role="alert">
        <p className="font-semibold">{problem === "notfound" ? "Phòng này không còn xem được." : "Không tải được phòng. Vui lòng thử lại."}</p>
        <div className="mt-4 flex justify-center gap-3">
          {problem === "error" ? <Button onClick={() => void load()}>Thử lại</Button> : null}
          <Link href="/hoi-vien/danh-sach-san" className="inline-flex h-11 items-center rounded-lg border border-primary px-4 text-sm font-semibold text-primary sm:h-9.5">
            Về Danh sách sân
          </Link>
        </div>
      </div>
    );
  }
  if (!room) {
    return (
      <p className="py-20 text-center text-muted" aria-busy>
        Đang tải…
      </p>
    );
  }

  const open = room.status === "open";
  // Host chưa có tài khoản: phòng ẩn, người từng ở phòng mở từ Lịch sử chỉ xem (mọi lệnh ghi đều 404)
  const writable = open && !room.is_hidden;
  const isHost = room.my_role === "host" && writable;
  const isMember = room.my_role !== "outsider";
  const hostName = room.members.find((m) => m.role === "host")?.display_name ?? "";
  const cur = room.current_match;
  const others = room.members.filter((m) => !m.is_me);
  const leavingGuestsOnly = room.my_role === "host" && others.length > 0 && others.every((m) => m.is_guest);
  const roomName = room.resource_name.replace(/^Sân (\d+)/, "Sân số $1");

  async function leave(): Promise<string | null> {
    const r = await write((v) => roomsApi.leave(id, v));
    if (r.error) return r.error;
    if (r.done) {
      toast("Đã rời phòng", roomName);
      router.push("/hoi-vien/danh-sach-san");
    } else setDialog(null); // phòng vừa đổi (E-ROOM-6): đã tải lại, bấm Rời phòng lại nếu vẫn muốn
    return null;
  }

  return (
    <>
      <PageBanner
        title={`Phòng: ${roomName}`}
        subtitle={`${room.members.length}/${MAX_MEMBERS} thành viên · Host: ${hostName} · ${hourRange(room.start_at, room.end_at)}${tierRangeText(room.tier_range) ? ` · ${tierRangeText(room.tier_range)}` : ""}`}
        aside={
          // Máy tính: "Rời phòng" ở banner; điện thoại: ở cuối trang
          isMember && writable ? (
            <button type="button" onClick={() => setDialog({ kind: "leave" })} className="h-10 rounded-lg bg-surface px-4 text-sm font-semibold text-danger hover:bg-primary-softer focus-ring max-lg:hidden">
              Rời phòng
            </button>
          ) : null
        }
      >
        <div className="relative mx-auto flex max-w-6xl gap-1 px-4" role="tablist" aria-label="Phòng" hidden={!MATCHES_READY}>
          {(
            [
              ["play", "Phòng chơi"],
              ["history", "Lịch sử trận đấu"],
            ] as const
          ).map(([k, base]) => {
            const label = k === "history" && matchTotal !== null ? `${base} (${matchTotal})` : base;
            return (
            <button
              key={k}
              type="button"
              role="tab"
              aria-selected={tab === k}
              onClick={() => setTab(k)}
              className={cn("-mb-px border-b-2 px-4 py-3 text-sm font-medium focus-ring", tab === k ? "border-surface font-bold text-surface" : "border-transparent text-surface/70 hover:text-surface")}
            >
              {label}
            </button>
            );
          })}
        </div>
      </PageBanner>

      <div className="mx-auto max-w-6xl space-y-4 px-4 py-6 sm:py-8">
        {!open ? <Alert variant="info">Phòng đã đóng. Bạn chỉ xem được thành viên và kết quả các trận.</Alert> : null}

        {open && room.is_hidden ? <Alert variant="info">Host chưa có tài khoản, phòng do quầy điều khiển.</Alert> : null}

        {!isMember && writable ? (
          <section className="flex flex-wrap items-center justify-between gap-3 rounded-card bg-surface p-4 shadow-card" aria-label="Vào phòng">
            <p className="text-sm">
              {room.my_invite_id !== null
                ? "Bạn được mời vào phòng này."
                : room.my_join_pending
                  ? "Bạn đã gửi yêu cầu vào phòng. Chờ Host duyệt."
                  : room.members.length >= MAX_MEMBERS
                    ? "Phòng đã đủ 8 người."
                    : joinBlockText(room.my_join_block) ?? "Bạn chưa ở trong phòng này."}
            </p>
            <div className="flex gap-2">
              {room.my_invite_id !== null ? (
                <>
                  <Button onClick={() => void inline(() => roomsApi.answerInvite(room.my_invite_id ?? 0, true), ["Đã vào phòng", roomName])} loading={busy} disabled={room.members.length >= MAX_MEMBERS}>
                    Nhận lời mời
                  </Button>
                  <Button variant="secondary" onClick={() => void inline(() => roomsApi.answerInvite(room.my_invite_id ?? 0, false))} disabled={busy}>
                    Từ chối
                  </Button>
                </>
              ) : room.my_join_pending ? (
                <Button variant="secondary" onClick={() => void inline(() => roomsApi.cancelRequest(id))} loading={busy}>
                  Hủy yêu cầu
                </Button>
              ) : (
                <Button
                  variant="secondary"
                  onClick={() => void inline((v) => roomsApi.requestJoin(id, v), ["Đã gửi yêu cầu vào phòng", "Host sẽ duyệt"])}
                  loading={busy}
                  disabled={room.members.length >= MAX_MEMBERS || Boolean(room.my_join_block)}
                  title={joinBlockText(room.my_join_block) ?? undefined}
                >
                  Xin vào
                </Button>
              )}
            </div>
          </section>
        ) : null}

        {tab === "history" ? (
          <RoomHistory roomId={id} />
        ) : (
          <div className="space-y-4">
            <MatchBoard
              room={room}
              lineup={lineup}
              canControl={isHost}
              byDesk={open && room.is_hidden}
              busy={busy}
              nowMs={nowMs}
              onFormat={(f) => void inline((v) => roomsApi.setFormat(id, f, v))}
              onDraw={() => void inline((v) => roomsApi.draw(id, v)).then(lineup.reset)}
              onStart={() => void inline((v) => roomsApi.start(id, v))}
              onFinish={() => setDialog({ kind: "result" })}
            />

            {isHost && room.invites.length > 0 ? (
              <section className="rounded-card bg-surface p-4 shadow-card sm:p-5" aria-labelledby="inv-title">
                <h2 id="inv-title" className="text-base font-bold">
                  Lời mời đang chờ · {room.invites.length}
                </h2>
                <ul className="mt-3 flex flex-wrap gap-2">
                  {room.invites.map((q) => (
                    <li key={q.id} className="inline-flex items-center gap-2 rounded-full border border-border py-1 pr-3 pl-1 text-sm">
                      <Avatar url={q.avatar_url} name={q.display_name} size={24} />
                      {q.display_name}
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}

            <section className="rounded-card bg-surface p-4 shadow-card sm:p-5" aria-labelledby="mem-title">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 id="mem-title" className="text-base font-bold">
                  Thành viên · {room.members.length}/{MAX_MEMBERS}
                </h2>
                {isHost ? (
                  // Điện thoại: hàng riêng dưới tiêu đề, nút thêm người chiếm phần còn lại
                  <div className="flex items-center gap-2 max-sm:w-full">
                    <JoinRequests
                      requests={room.join_requests}
                      full={room.members.length >= MAX_MEMBERS}
                      busy={busy}
                      nowMs={nowMs}
                      onDecide={(q, approve) => void inline((v) => roomsApi.decide(id, q.id, approve, v), approve ? ["Đã duyệt", q.display_name] : undefined)}
                    />
                    <Button
                      variant="secondary"
                      title={room.members.length >= MAX_MEMBERS ? `Phòng đã đủ ${MAX_MEMBERS} người.` : undefined}
                      onClick={() => setDialog({ kind: "add" })}
                      disabled={room.members.length >= MAX_MEMBERS}
                      className="h-11 whitespace-nowrap text-primary max-sm:flex-1 sm:h-10"
                    >
                      <UserPlusIcon />
                      Thêm người chơi
                    </Button>
                  </div>
                ) : null}
              </div>
              <ul className={cn("mt-4 grid grid-cols-2 gap-3 lg:grid-cols-4", isHost && "select-none")}>
                {room.members.map((m) => (
                  <MemberTile
                    key={m.id}
                    m={m}
                    isMe={m.is_me}
                    canManage={isHost && !m.is_me}
                    onKick={() => setDialog({ kind: "kick", m })}
                    onTransfer={() => setDialog({ kind: "transfer", m })}
                    onDragStart={lineup.dragMember(m)}
                  />
                ))}
                {Array.from({ length: Math.max(0, MAX_MEMBERS - room.members.length) }, (_, i) => (
                  <EmptySeat key={`empty-${i}`} onAdd={isHost ? () => setDialog({ kind: "add" }) : undefined} />
                ))}
              </ul>
            </section>
          </div>
        )}

        {isMember && writable ? (
          <div className="flex justify-end pt-2 lg:hidden">
            <button
              type="button"
              onClick={() => setDialog({ kind: "leave" })}
              className="h-10 rounded-lg border border-danger/40 bg-surface px-4 text-sm font-semibold text-danger hover:bg-danger-soft focus-ring"
            >
              Rời phòng
            </button>
          </div>
        ) : null}
      </div>

      {lineup.overlays}
      {dialog?.kind === "leave" && writable ? (
        <ConfirmDialog
          title="Rời phòng?"
          body={leavingGuestsOnly ? "Trong phòng chỉ còn khách chưa có tài khoản. Bạn rời đi thì phòng không còn hiện trên web, quầy vẫn điều khiển được." : room.my_role === "host" ? "Bạn là Host. Rời phòng sẽ chuyển quyền Host cho một thành viên còn lại (chọn ngẫu nhiên); không còn ai thì phòng đóng." : "Bạn sẽ không còn trong phòng này. Muốn vào lại, bạn cần xin vào hoặc được mời."}
          confirmLabel="Rời phòng"
          danger
          onClose={() => setDialog(null)}
          onConfirm={leave}
        />
      ) : null}
      {dialog?.kind === "kick" ? (
        <ConfirmDialog
          title={`Mời ${dialog.m.display_name} ra khỏi phòng?`}
          body={`${dialog.m.display_name} sẽ không còn trong phòng này. Kết quả các trận đã lưu vẫn giữ trong Lịch sử và Xếp hạng.`}
          confirmLabel="Mời ra"
          danger
          onClose={() => setDialog(null)}
          onConfirm={async () => {
            const target = dialog.m;
            const r = await write((v) => roomsApi.kick(id, target.id, v));
            if (r.error) return r.error;
            if (r.done) toast("Đã mời ra khỏi phòng", target.display_name);
            setDialog(null);
            return null;
          }}
        />
      ) : null}
      {dialog?.kind === "transfer" ? (
        <ConfirmDialog
          title={`Chuyển quyền host cho ${dialog.m.display_name}?`}
          body={`${dialog.m.display_name} sẽ được bốc, bắt đầu / kết thúc trận và quản lý thành viên. Bạn trở thành thành viên thường.`}
          confirmLabel="Chuyển quyền"
          onClose={() => setDialog(null)}
          onConfirm={async () => {
            const target = dialog.m;
            const r = await write((v) => roomsApi.transferHost(id, target.id, v));
            if (r.error) return r.error;
            if (r.done) toast("Đã chuyển quyền host", target.display_name);
            setDialog(null);
            return null;
          }}
        />
      ) : null}
      {dialog?.kind === "add" ? (
        <AddPlayerDialog
          count={room.members.length}
          writable={writable}
          tierText={tierRangeText(room.tier_range)}
          guest={{
            label: "Khách vãng lai",
            note: "Khách vào phòng ngay và được lưu thành hội viên của sân. Khách đăng ký bằng số này thì nhận lại lịch sử chơi.",
            tierRequired: Boolean(room.tier_range),
            submit: (guest) => addGuest(guest, dialog.target),
            place: (e, kit) => (e.code === "E-MEM-11" ? { offer: { text: "Số này đã có tài khoản hội viên.", label: "Mời hội viên", onPick: kit.showOther } } : undefined),
          }}
          other={{
            label: "Mời hội viên",
            submitLabel: "Gửi lời mời",
            render: (kit, inputRef) => (
              <InviteForm
                kit={kit}
                inputRef={inputRef}
                onSend={async (phone) => {
                  const r = await write((v) => roomsApi.invite(id, phone, v));
                  if (r.error) return r.error;
                  if (r.done) toast("Đã gửi lời mời", "Người chơi sẽ nhận thông báo");
                  setDialog(null);
                  return null;
                }}
              />
            ),
          }}
          onClose={() => setDialog(null)}
        />
      ) : null}
      {dialog?.kind === "result" && cur?.status === "playing" ? (
        <ResultDialog
          match={cur}
          onClose={() => setDialog(null)}
          onSave={async (a, b) => {
            const r = await write((v) => roomsApi.saveResult(id, cur.no, a, b, v));
            if (r.error) return r.error;
            if (r.done) {
              toast(`Đã lưu trận #${cur.no}`, `Đội ${a > b ? "A" : "B"} thắng ${Math.max(a, b)} – ${Math.min(a, b)}`);
              setTab("play");
            }
            setDialog(null);
            return null;
          }}
        />
      ) : null}
      {cheer ? <LiveRecordTakeover key={cheer.record_id} record={cheer} onClose={closeCheer} /> : null}
    </>
  );
}

/** Chỗ chưa có người; Host bấm vào để thêm (`onAdd`), người khác chỉ xem. */
function EmptySeat({ onAdd }: { onAdd?: () => void }) {
  const seat = "flex min-h-14 w-full items-center gap-2.5 rounded-lg border border-dashed border-border-strong px-3 text-sm";
  const body = (
    <>
      <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-full border border-dashed border-border-strong">
        {onAdd ? "+" : null}
      </span>
      Chỗ trống
    </>
  );
  if (!onAdd) return <li className={cn(seat, "text-subtle")}>{body}</li>;
  return (
    <li>
      <button type="button" aria-label="Chỗ trống. Thêm người chơi" aria-haspopup="dialog" onClick={onAdd} className={cn(seat, "text-left text-muted hover:border-primary hover:bg-primary-softer hover:text-primary focus-ring")}>
        {body}
      </button>
    </li>
  );
}

function MemberTile({ m, isMe, canManage, onKick, onTransfer, onDragStart }: { m: RoomMember; isMe: boolean; canManage: boolean; onKick: () => void; onTransfer: () => void; onDragStart?: (e: React.PointerEvent) => void }) {
  const [menu, setMenu] = useState(false);
  return (
    <li
      onPointerDown={onDragStart}
      className={cn("group/tile relative flex min-h-14 items-center gap-2.5 rounded-lg border px-3 py-1.5", isMe ? "border-primary/25 bg-primary-softer" : "border-border", onDragStart && "cursor-grab select-none")}
    >
      <Avatar url={m.avatar_url} name={m.display_name} size={32} />
      <span className="min-w-0 flex-1">
        {/* Điện thoại: ô hẹp nên tên được hai dòng và chiếm hết bề ngang, nút ··· nằm ở góc dưới, ngang hàng nhãn */}
        <span className="block truncate text-sm font-semibold max-sm:line-clamp-2 max-sm:wrap-break-word max-sm:whitespace-normal">{m.display_name}</span>
        <span className={cn("mt-0.5 flex flex-wrap items-center gap-1", canManage && "max-sm:min-h-8 max-sm:pr-7")}>
          {m.role === "host" ? (
            <span className="inline-flex items-center gap-1 rounded-full bg-accent/25 px-2 py-0.5 text-xs font-semibold">
              <Crown className="size-3" />
              Host
            </span>
          ) : null}
          {m.is_guest ? <span className="rounded-full bg-background px-2 py-0.5 text-xs font-semibold ring-1 ring-border">Khách</span> : null}
          {isMe ? <span className="rounded-full bg-surface px-2 py-0.5 text-xs font-semibold ring-1 ring-border">Bạn</span> : null}
          {m.queue_state === "playing" ? <span className="text-xs whitespace-nowrap text-muted">Đang chơi</span> : null}
        </span>
      </span>
      {canManage ? (
        <div className="relative max-sm:absolute max-sm:right-1.5 max-sm:bottom-1.5" onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && setMenu(false)}>
          <button
            type="button"
            aria-label={`Tùy chọn cho ${m.display_name}`}
            aria-haspopup="menu"
            aria-expanded={menu}
            onClick={() => setMenu((o) => !o)}
            onKeyDown={(e) => e.key === "Escape" && setMenu(false)}
            className="grid size-8 place-items-center rounded-lg text-muted hover:bg-primary-softer hover:text-foreground focus-ring"
          >
            <span aria-hidden>···</span>
          </button>
          {menu ? (
            // Điện thoại, ô cột trái: canh mép phải với nút thì menu tràn mép trái màn hình
            <div role="menu" className="absolute top-full right-0 z-20 mt-1 w-52 max-sm:group-odd/tile:right-auto max-sm:group-odd/tile:-left-20 rounded-card bg-surface p-1.5 text-sm shadow-card ring-1 ring-border">
              {/* Khách chưa có tài khoản không làm Host được */}
              {m.is_guest ? null : (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenu(false);
                    onTransfer();
                  }}
                  className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left hover:bg-primary-softer focus-ring"
                >
                  <Crown className="size-4" />
                  Chuyển quyền host
                </button>
              )}
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setMenu(false);
                  onKick();
                }}
                className="w-full rounded-lg px-3 py-2 text-left text-danger hover:bg-primary-softer focus-ring"
              >
                Mời ra khỏi phòng
              </button>
            </div>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}
