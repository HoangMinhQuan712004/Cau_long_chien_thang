"use client";

import { useEffect, useRef, useSyncExternalStore } from "react";

// Tin "phòng vừa đổi" (websocket /api/v1/member-area/rooms/live, chỉ hội viên đã đăng nhập): có người xin vào,
// Host duyệt / từ chối, đổi đội hình, lưu kết quả... -> màn đang mở tải lại phòng ngay thay vì chờ lượt polling.
// Tin chỉ mang id phòng; nội dung vẫn đọc qua API như cũ. Cả trang dùng chung một kết nối.

const PATH = "/api/v1/member-area/rooms/live";
const UNAUTHORIZED = 4401; // phiên hết hạn / chưa đăng nhập: làm mới phiên rồi nối lại
const FORBIDDEN_ORIGIN = 4403;

/** `roomId` = phòng vừa đổi; `null` = vừa nối lại sau khi rớt mạng (có thể lỡ tin): tải lại hết. */
type Listener = (roomId: number | null) => void;

const listeners = new Set<Listener>();
const statusListeners = new Set<() => void>();
let ws: WebSocket | null = null;
let timer: ReturnType<typeof setTimeout> | undefined;
let delay = 1000;
let refreshes = 0;
let connected = false;
let everOpened = false;

function setConnected(value: boolean) {
  if (connected === value) return;
  connected = value;
  statusListeners.forEach((fn) => fn());
}

function later() {
  if (listeners.size === 0) return;
  clearTimeout(timer);
  timer = setTimeout(open, delay);
  delay = Math.min(delay * 2, 30_000);
}

function open() {
  if (listeners.size === 0 || ws) return;
  const socket = new WebSocket(`${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}${PATH}`);
  ws = socket;
  socket.onopen = () => {
    delay = 1000;
    refreshes = 0;
    setConnected(true);
    if (everOpened) listeners.forEach((fn) => fn(null));
    everOpened = true;
  };
  socket.onmessage = (m) => {
    let msg: unknown;
    try {
      msg = JSON.parse(String(m.data));
    } catch {
      return;
    }
    const e = msg as { event?: unknown; room_id?: unknown };
    if (e.event === "room.changed" && typeof e.room_id === "number") {
      const roomId = e.room_id;
      listeners.forEach((fn) => fn(roomId));
    }
  };
  socket.onclose = (e) => {
    if (ws === socket) ws = null;
    setConnected(false);
    if (listeners.size === 0 || e.code === FORBIDDEN_ORIGIN) return;
    if (e.code === UNAUTHORIZED) {
      if (refreshes++ >= 2) return; // làm mới không được: thôi nghe, polling vẫn chạy
      void fetch("/api/v1/auth/refresh", { method: "POST", credentials: "include" })
        .then((r) => (r.ok ? open() : undefined))
        .catch(later);
      return;
    }
    later();
  };
}

function close() {
  clearTimeout(timer);
  const socket = ws;
  ws = null;
  socket?.close();
  everOpened = false;
  setConnected(false);
}

function subscribeStatus(fn: () => void) {
  statusListeners.add(fn);
  return () => {
    statusListeners.delete(fn);
  };
}

/**
 * Gọi `onChange(roomId)` ngay khi một phòng vừa đổi (khi màn đang mở). Trả về `true` khi đang nối được –
 * lúc đó polling chỉ còn là lưới an toàn, có thể thưa ra.
 */
export function useLiveRooms(onChange: Listener): boolean {
  const handler = useRef(onChange);
  useEffect(() => {
    handler.current = onChange;
  }, [onChange]);

  useEffect(() => {
    const listener: Listener = (roomId) => handler.current(roomId);
    listeners.add(listener);
    open();
    return () => {
      listeners.delete(listener);
      if (listeners.size === 0) close();
    };
  }, []);

  return useSyncExternalStore(
    subscribeStatus,
    () => connected,
    () => false,
  );
}

/** Gộp các tin tới trong bấy nhiêu ms thành một lần tải lại, cộng trễ ngẫu nhiên để các máy không hỏi server cùng lúc. */
const GROUP_MS = 2500;
const JITTER_MS = 2000;

/**
 * Như `useLiveRooms`, cho màn danh sách: một phòng đổi thì mọi người đang mở màn đều nhận tin, nên không tải lại theo từng tin.
 * `urgent(roomId)` = true ⇒ tải lại ngay. Tab ẩn thì bỏ qua: `usePolling` tải lại khi quay lại tab.
 */
export function useLiveRoomsGrouped(reload: () => void, urgent?: (roomId: number) => boolean): boolean {
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(
    () => () => {
      clearTimeout(timer.current);
      timer.current = undefined;
    },
    [],
  );

  return useLiveRooms((roomId) => {
    const run = () => {
      clearTimeout(timer.current);
      timer.current = undefined;
      if (document.visibilityState === "visible") reload();
    };
    if (roomId !== null && urgent?.(roomId)) run();
    else timer.current ??= setTimeout(run, GROUP_MS + Math.random() * JITTER_MS);
  });
}
