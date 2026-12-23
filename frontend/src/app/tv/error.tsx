"use client";

import { useEffect } from "react";
import { reloadIfUp } from "@/components/tv/use-kiosk";

const RELOAD_MS = 30_000;

/** Không ai bấm "Thử lại" trên TV: nền tối, tự tải lại. */
export default function TvError() {
  useEffect(() => {
    const timer = setInterval(() => void reloadIfUp(), RELOAD_MS);
    return () => clearInterval(timer);
  }, []);
  return <main className="fixed inset-0 cursor-none bg-[#06180f]" />;
}
