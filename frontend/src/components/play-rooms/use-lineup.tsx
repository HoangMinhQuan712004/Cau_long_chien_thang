"use client";

import { useEffect, useRef, useState } from "react";
import { toast } from "@/lib/feedback";
import type { CourtEditor, EditorPlayer } from "./court";
import { type Draft, fromMatch, idsOf, isFull, place, remove, sameLineup, type SlotRef, type SlotTarget, stillOpen, swap, switchTeam, targetOf } from "./lineup";
import { type DragSource, type DropTarget, useLineupDrag } from "./lineup-drag";
import { SlotDialog, type SlotDialogState } from "./slot-dialog";
import type { BoardMember, BoardRoom } from "./types";
import { MATCHES_READY } from "./utils";

/** Kết quả một lệnh ghi: `done` khi thật sự được áp dụng; `error` null mà chưa `done` = phòng vừa đổi, đã tải lại. */
export type Saved = { done: boolean; error: string | null };

type Options = {
  room: BoardRoom | null;
  /** Host, hoặc người quản trị (mục 335), và phòng còn ghi được. */
  canControl: boolean;
  busy: boolean;
  setBusy: (busy: boolean) => void;
  save: (teamA: number[], teamB: number[]) => Promise<Saved>;
  /** Sân nằm trong hộp thoại (màn Admin). */
  inDialog?: boolean;
  /** Mở hộp Thêm người chơi cho một ô; undefined khi không được thêm người. */
  onAddNew?: (target: SlotTarget) => void;
};

export type Lineup = {
  /** Có khi được xếp đội (chưa có trận đang chơi). */
  editor: CourtEditor | undefined;
  hasDraft: boolean;
  /** Id dòng thành viên đang ở trên sân (bản nháp hoặc đội hình đã lưu). */
  placedIds: ReadonlySet<number>;
  /** `onPointerDown` để kéo người chưa xếp vào sân; undefined khi không kéo được. */
  dragMember: (m: BoardMember) => ((e: React.PointerEvent) => void) | undefined;
  pickMember: (m: BoardMember) => void;
  /** Vừa thêm người `id` cho ô `target`: đặt vào ô khi phòng đã có người đó; ô không còn nhận được thì để ở Chờ lượt. */
  placeNew: (target: SlotTarget, id: number) => void;
  /** Bỏ bản nháp (sau khi bốc). */
  reset: () => void;
  /** Bóng đang kéo + hộp chọn ô: đặt một lần ở cuối màn. */
  overlays: React.ReactNode;
};

/** Đội hình đang hiển thị: bản nháp (nếu còn hợp lệ) hoặc đội hình đã lưu trên server (trận `drawn`). */
function deriveLineup(room: BoardRoom | null, draft: Draft | null, canControl: boolean) {
  if (!room) return null;
  const cur = room.current_match;
  const playing = cur?.status === "playing";
  const memberIds = new Set(room.members.map((m) => m.id));
  const server = fromMatch(room.format, cur);
  // Bỏ bản nháp khi đổi thể thức, có người rời phòng hoặc trận đã bắt đầu
  const valid = draft !== null && draft.format === room.format && !playing && idsOf(draft).every((id) => memberIds.has(id));
  return { server, base: valid && draft ? draft : server, hasDraft: valid, editable: canControl && !playing && MATCHES_READY };
}

/** Xếp đội hình (T-027): bản nháp trên máy, đủ người mới gửi. Dùng chung cho màn Host và Theo dõi sân của Admin. */
export function useLineup({ room, canControl, busy, setBusy, save, inDialog = false, onAddNew }: Options): Lineup {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [slotDlg, setSlotDlg] = useState<SlotDialogState | null>(null);
  const [arrival, setArrival] = useState<{ target: SlotTarget; id: number } | null>(null);
  const settled = useRef<typeof arrival>(null);
  const lu = deriveLineup(room, draft, canControl);

  /** Sửa đội hình: đủ người thì gửi lên server (tạo / thay trận `drawn`), chưa đủ thì giữ bản nháp. */
  function edit(fn: (d: Draft) => Draft) {
    if (!lu || !lu.editable || busy) return;
    const next = fn(lu.base);
    if (!isFull(next)) return setDraft(next);
    if (!lu.hasDraft && sameLineup(next, lu.server)) return;
    void send(next);
  }

  async function send(next: Draft) {
    setDraft(next);
    setBusy(true);
    const a = next.a as number[];
    const b = next.b as number[];
    let r = await save(a, b);
    // Phòng vừa đổi (E-ROOM-6): `save` đã tải lại, gửi lại đúng đội hình một lần với version mới
    if (!r.done && !r.error) r = await save(a, b);
    setBusy(false);
    if (r.done) setDraft(null);
    else if (r.error) toast(r.error, undefined, "error");
  }

  // Bản nháp có id chưa ở trong phòng thì bị bỏ (deriveLineup), nên đợi phòng tải xong mới đặt. Mỗi người chỉ xử lý một lần.
  useEffect(() => {
    if (!arrival || settled.current === arrival || busy) return;
    const m = room?.members.find((x) => x.id === arrival.id);
    if (!lu || !m) return;
    settled.current = arrival;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- đặt người vào ô đúng lúc phòng vừa tải xong
    if (lu.editable && stillOpen(lu, arrival.target)) edit((d) => place(d, m.id, arrival.target.ref));
    else toast(`Đã thêm ${m.display_name}`, "Đang ở Chờ lượt", "info");
  });

  function handleDrop(src: DragSource, target: DropTarget, inCourt: boolean) {
    if (src.kind === "member") {
      if (target) edit((d) => place(d, src.id, target));
    } else if (target) edit((d) => swap(d, src.ref, target));
    else if (!inCourt) edit((d) => remove(d, src.ref)); // kéo ra ngoài sân = bỏ khỏi ô
  }
  const drag = useLineupDrag(handleDrop, inDialog);

  const person = (id: number | null): EditorPlayer | null => {
    const m = room?.members.find((x) => x.id === id);
    return m ? { member_id: m.id, display_name: m.display_name, avatar_url: m.avatar_url } : null;
  };
  const editor: CourtEditor | undefined = lu?.editable
    ? {
        a: lu.base.a.map(person),
        b: lu.base.b.map(person),
        over: drag.over,
        onSlot: (ref: SlotRef) => setSlotDlg({ kind: "slot", ref }),
        onRemove: (ref: SlotRef) => edit((d) => remove(d, ref)),
        onDragStart: (e, ref, label) => drag.begin(e, { kind: "slot", ref }, label),
      }
    : undefined;
  const placedIds = new Set(lu ? idsOf(lu.base) : []);
  const closeAnd = (fn: (d: Draft) => Draft) => {
    setSlotDlg(null);
    edit(fn);
  };

  return {
    editor,
    hasDraft: lu?.hasDraft ?? false,
    placedIds,
    dragMember: (m) =>
      editor && !placedIds.has(m.id)
        ? (e) => {
            // Nhấn vào nút nằm trong thẻ (ba chấm, mục menu) là bấm nút, không phải kéo thẻ
            const button = (e.target as Element).closest("button");
            if (!button || button === e.currentTarget) drag.begin(e, { kind: "member", id: m.id }, m.display_name);
          }
        : undefined,
    pickMember: (m) => setSlotDlg({ kind: "member", id: m.id }),
    placeNew: (target, id) => setArrival({ target, id }),
    reset: () => setDraft(null),
    overlays: (
      <>
        {drag.ghost}
        {slotDlg && room && lu?.editable ? (
          <SlotDialog
            key={JSON.stringify(slotDlg)}
            state={slotDlg}
            draft={lu.base}
            members={room.members}
            onClose={() => setSlotDlg(null)}
            onPlace={(mid, ref) => closeAnd((d) => place(d, mid, ref))}
            onSwitchTeam={(ref) => closeAnd((d) => switchTeam(d, ref))}
            onRemove={(ref) => closeAnd((d) => remove(d, ref))}
            onAddNew={
              onAddNew
                ? (ref) => {
                    setSlotDlg(null);
                    onAddNew(targetOf(lu, ref));
                  }
                : undefined
            }
          />
        ) : null}
      </>
    ),
  };
}
