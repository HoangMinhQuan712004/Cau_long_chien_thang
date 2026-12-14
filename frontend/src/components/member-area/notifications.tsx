"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { roomsApi } from "@/components/play-rooms/requests";
import type { NotificationItem } from "@/components/play-rooms/types";
import { usePolling } from "@/hooks/use-polling";

type Ctx = { items: NotificationItem[]; unread: number; reload: () => Promise<void> };

const NotificationsCtx = createContext<Ctx | null>(null);

export function useNotifications(): Ctx {
  const c = useContext(NotificationsCtx);
  if (!c) throw new Error("useNotifications ngoài NotificationsProvider");
  return c;
}

/** Thông báo của hội viên: một nguồn hỏi server cho cả hai chuông (app bar điện thoại + header máy tính). */
export function NotificationsProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unread, setUnread] = useState(0);

  const reload = useCallback(async () => {
    const res = await roomsApi.listNotifications();
    if (!res.ok) return;
    setItems(res.data.items);
    setUnread(res.data.unread_count);
  }, []);

  useEffect(() => {
    // Mở ở tab nền: chờ tab hiện, usePolling gọi ngay lúc đó
    // eslint-disable-next-line react-hooks/set-state-in-effect -- tải lần đầu khi vào khu hội viên
    if (document.visibilityState === "visible") void reload();
  }, [reload]);
  usePolling(() => void reload(), 15_000);

  const value = useMemo<Ctx>(() => ({ items, unread, reload }), [items, unread, reload]);
  return <NotificationsCtx.Provider value={value}>{children}</NotificationsCtx.Provider>;
}
