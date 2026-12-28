"use client";

import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { errorText, type WriteResult } from "@/lib/api/write";
import { cn } from "@/lib/cn";
import { toast } from "@/lib/feedback";
import { BAD_IMAGE } from "@/lib/image-file";
import { CROP_VIEW, CropFrame, CropLayer, CropZoom, useCropArea } from "./crop-area";
import type { Crop } from "./types";

const PREVIEW = 96; // xem trước tròn, đúng cỡ hero

/** Hộp cắt ảnh: kéo để dời, thanh trượt để phóng to; "Lưu ảnh" lưu ngay (T-016 AC18). */
export function CropDialog({ file, upload, shape = "round", title = "Cắt ảnh đại diện", savedText = "Đã cập nhật ảnh đại diện", onClose, onSaved }: {
  file: File;
  /** Khung cắt vuông, xem trước tròn (ảnh đại diện) / vuông (logo); "wide": khung 2:1, không cần xem trước (ảnh quảng cáo). */
  shape?: "round" | "square" | "wide";
  title?: string;
  savedText?: string;
  /** Gửi ảnh + vùng cắt (mỗi khu một API). */
  upload: (file: File, crop: Crop) => Promise<WriteResult<{ avatar_url: string }>>;
  onClose: () => void;
  onSaved: (url: string) => void;
}) {
  const area = useCropArea(file, shape === "wide" ? CROP_VIEW.wide : CROP_VIEW.square);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const sending = useRef(false);
  const banner = area.isBroken ? BAD_IMAGE : error;

  async function save() {
    if (sending.current || !area.isReady) return;
    sending.current = true;
    setBusy(true);
    setError("");
    const res = await upload(file, area.crop());
    sending.current = false;
    setBusy(false);
    if (!res.ok) return setError(res.error.code === "E-HV-13" ? res.error.message : errorText(res.error));
    toast(savedText);
    onSaved(res.data.avatar_url);
  }

  return (
    <Modal
      open
      locked={busy && shape === "wide"}
      onClose={onClose}
      title={title}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Hủy
          </Button>
          <Button onClick={save} loading={busy} disabled={!area.isReady}>
            {busy ? "Đang lưu…" : "Lưu ảnh"}
          </Button>
        </>
      }
    >
      {banner ? (
        <p role="alert" className="rounded-lg border border-danger/40 bg-danger-soft p-3 text-sm text-danger">
          {banner}
        </p>
      ) : null}
      <div className={cn("flex flex-col items-center gap-4", shape !== "wide" && "sm:flex-row sm:items-start")}>
        <CropFrame area={area} />
        <div className={cn("flex w-full flex-col items-center gap-4", shape !== "wide" && "sm:w-auto")}>
          {shape !== "wide" ? (
            <div>
              <p className="mb-1.5 text-center text-label font-semibold text-muted">Xem trước</p>
              <div style={{ width: PREVIEW, height: PREVIEW }} className={cn("relative overflow-hidden bg-background ring-1 ring-border", shape === "round" ? "rounded-full" : "rounded-lg")}>
                <CropLayer area={area} k={PREVIEW / CROP_VIEW.square.w} />
              </div>
            </div>
          ) : null}
          <CropZoom area={area} />
        </div>
      </div>
    </Modal>
  );
}
