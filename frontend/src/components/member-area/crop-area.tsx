"use client";

import { useEffect, useRef, useState } from "react";
import type { Crop } from "./types";

// Khung cắt ảnh dùng chung (ảnh đại diện, logo, ảnh quảng cáo): kéo để dời, thanh trượt để phóng to.

/** Cỡ khung cắt trên màn hình (px): vuông, hoặc ngang 2:1. */
export const CROP_VIEW = { square: { w: 280, h: 280 }, wide: { w: 280, h: 140 } };
const MAX_ZOOM = 4;

export function useCropArea(file: File, view: { w: number; h: number }) {
  const [src] = useState(() => URL.createObjectURL(file));
  const [dim, setDim] = useState<{ w: number; h: number } | null>(null);
  const [isBroken, setIsBroken] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [pos, setPos] = useState({ x: 0, y: 0 }); // góc trên trái của ảnh trong khung
  const drag = useRef<{ px: number; py: number; ox: number; oy: number } | null>(null);

  // Hủy URL tạm sau khi đóng hộp. Hoãn một nhịp: StrictMode (dev) chạy dọn dẹp rồi chạy lại effect, hủy ngay thì ảnh không tải được
  const revokeTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => {
    clearTimeout(revokeTimer.current);
    return () => {
      revokeTimer.current = setTimeout(() => URL.revokeObjectURL(src));
    };
  }, [src]);

  // Cỡ ảnh gốc → khung mặc định: giữa ảnh, lớn nhất có thể
  useEffect(() => {
    const img = new Image();
    img.onload = () => {
      const w = img.naturalWidth;
      const h = img.naturalHeight;
      const s = Math.max(view.w / w, view.h / h);
      setDim({ w, h });
      setPos({ x: (view.w - w * s) / 2, y: (view.h - h * s) / 2 });
    };
    img.onerror = () => setIsBroken(true);
    img.src = src;
  }, [src, view]);

  const base = dim ? Math.max(view.w / dim.w, view.h / dim.h) : 1;
  const scale = base * zoom;
  const clamp = (x: number, y: number, s = scale) => ({
    x: dim ? Math.min(0, Math.max(view.w - dim.w * s, x)) : 0,
    y: dim ? Math.min(0, Math.max(view.h - dim.h * s, y)) : 0,
  });

  function changeZoom(z: number) {
    if (!dim) return;
    const ns = base * z;
    // Giữ nguyên điểm giữa khung khi phóng to / thu nhỏ
    const cx = (view.w / 2 - pos.x) / scale;
    const cy = (view.h / 2 - pos.y) / scale;
    setZoom(z);
    setPos(clamp(view.w / 2 - cx * ns, view.h / 2 - cy * ns, ns));
  }

  return {
    view,
    src,
    isReady: dim !== null,
    /** Trình duyệt không đọc được tệp. */
    isBroken,
    zoom,
    changeZoom,
    /** Vùng đang chọn theo pixel ảnh gốc. */
    crop: (): Crop => ({ x: -pos.x / scale, y: -pos.y / scale, size: view.w / scale }),
    /** Vị trí ảnh trong khung thu nhỏ `k` lần (null khi chưa đọc xong). */
    layer: (k = 1): React.CSSProperties | null =>
      dim && { position: "absolute", left: pos.x * k, top: pos.y * k, width: dim.w * scale * k, height: dim.h * scale * k, maxWidth: "none" },
    frame: {
      onPointerDown: (e: React.PointerEvent) => {
        e.currentTarget.setPointerCapture(e.pointerId);
        drag.current = { px: e.clientX, py: e.clientY, ox: pos.x, oy: pos.y };
      },
      onPointerMove: (e: React.PointerEvent) => {
        const d = drag.current;
        if (d) setPos(clamp(d.ox + e.clientX - d.px, d.oy + e.clientY - d.py));
      },
      onPointerUp: () => {
        drag.current = null;
      },
      onPointerCancel: () => {
        drag.current = null;
      },
    },
  };
}

type Area = ReturnType<typeof useCropArea>;

/** Ảnh đang cắt, đặt trong khung `relative overflow-hidden` cỡ `view × k`. */
export function CropLayer({ area, k }: { area: Area; k?: number }) {
  const style = area.layer(k);
  // eslint-disable-next-line @next/next/no-img-element -- xem trước tệp đang chọn (blob:)
  return style ? <img src={area.src} alt="" draggable={false} style={style} /> : null;
}

export function CropFrame({ area }: { area: Area }) {
  return (
    <div
      role="img"
      aria-label="Khung cắt ảnh: kéo để dời ảnh"
      style={{ width: area.view.w, height: area.view.h, touchAction: "none" }}
      className="relative shrink-0 cursor-grab overflow-hidden rounded-lg bg-background active:cursor-grabbing"
      {...area.frame}
    >
      <CropLayer area={area} />
      <span aria-hidden className="pointer-events-none absolute inset-0 rounded-lg ring-1 ring-black/10 ring-inset" />
    </div>
  );
}

export function CropZoom({ area }: { area: Area }) {
  return (
    <label className="flex w-full flex-col gap-1.5 text-label font-semibold text-muted">
      Phóng to
      <input
        type="range"
        min={1}
        max={MAX_ZOOM}
        step={0.01}
        value={area.zoom}
        disabled={!area.isReady}
        onChange={(e) => area.changeZoom(Number(e.target.value))}
        className="w-full accent-primary"
      />
    </label>
  );
}
