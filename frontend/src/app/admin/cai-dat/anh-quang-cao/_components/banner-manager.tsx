"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CropDialog } from "@/components/member-area/crop-dialog";
import { ConfirmDialog } from "@/components/play-rooms/confirm-dialog";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { ImageIcon, PlusIcon } from "@/components/ui/icons";
import { Skeleton } from "@/components/ui/skeleton";
import type { Dictionary } from "@/i18n/dictionaries";
import { type ApiError, errorText, type WriteResult } from "@/lib/api/write";
import { toast } from "@/lib/feedback";
import { fill } from "@/lib/format";
import { BAD_IMAGE, IMAGE_ACCEPT, isImageFile } from "@/lib/image-file";
import { AddBannerDialog, EditBannerDialog } from "./banner-dialogs";
import { type Banner, type BannerList, deleteBanner, editBanner, isStale, listBanners, orderBanners, replaceBannerImage } from "./banner-requests";
import { BannerRow } from "./banner-row";

type Open =
  | { kind: "add"; file: File }
  | { kind: "replace"; file: File; banner: Banner }
  | { kind: "edit"; banner: Banner }
  | { kind: "remove"; banner: Banner };

/** Danh sách ảnh quảng cáo: mọi thao tác lưu ngay, từng việc một; máy khác vừa đổi (404 / 409) ⇒ báo và tải lại. */
export function BannerManager({ t }: { t: Dictionary["siteBanners"] }) {
  const [list, setList] = useState<BannerList | null>(null);
  const [hasFailed, setHasFailed] = useState(false);
  const [open, setOpen] = useState<Open | null>(null);
  const [announce, setAnnounce] = useState("");
  const input = useRef<HTMLInputElement>(null);
  // Ảnh sắp được đổi khi chọn tệp; null = thêm ảnh mới
  const replacing = useRef<Banner | null>(null);
  const isBusy = useRef(false);
  // Lượt tải gần nhất: thao tác ghi làm lượt tải đang chạy thành cũ (bỏ kết quả), xong thao tác thì tải lại
  const loadId = useRef(0);
  const isLoading = useRef(false);

  const load = useCallback(async () => {
    const id = ++loadId.current;
    isLoading.current = true;
    const data = await listBanners();
    if (id !== loadId.current) return;
    isLoading.current = false;
    if (data) setList(data);
    setHasFailed(!data);
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- tải khi vào trang
    void load();
  }, [load]);

  const setItems = (change: (items: Banner[]) => Banner[]) => setList((l) => l && { ...l, items: change(l.items) });
  /** Ghi kết quả một thao tác đã xong vào danh sách. */
  const apply = (change: (items: Banner[]) => Banner[]) => {
    loadId.current++;
    setItems(change);
    if (isLoading.current) void load();
  };
  const put = (b: Banner) => apply((items) => items.map((x) => (x.id === b.id ? b : x)));

  function failed(error: ApiError) {
    toast(errorText(error), undefined, "error");
    void load();
  }

  /** Đang chạy một thao tác thì bỏ qua lần bấm này (null). */
  async function run<R>(send: () => Promise<WriteResult<R>>): Promise<WriteResult<R> | null> {
    if (isBusy.current) return null;
    isBusy.current = true;
    loadId.current++;
    try {
      return await send();
    } finally {
      isBusy.current = false;
    }
  }

  async function toggle(b: Banner) {
    const res = await run(() => editBanner(b.id, { is_active: !b.is_active }));
    if (res?.ok) put(res.data);
    else if (res) failed(res.error);
  }

  async function move(from: number, step: -1 | 1) {
    if (!list || isBusy.current) return;
    const items = [...list.items];
    const [banner] = items.splice(from, 1);
    items.splice(from + step, 0, banner);
    setItems(() => items);
    const res = await run(() => orderBanners(items.map((b) => b.id)));
    if (res?.ok) {
      // Server trả đủ danh sách mới nhất
      loadId.current++;
      isLoading.current = false;
      setList(res.data);
      setAnnounce(fill(t.moved, { name: banner.description, pos: from + step + 1, total: items.length }));
    } else if (res) failed(res.error);
  }

  /** Trả câu lỗi để hiện trong hộp xác nhận, null khi xong. */
  async function remove(b: Banner): Promise<string | null> {
    const res = await deleteBanner(b.id);
    // 404: đã bị xóa ở nơi khác (hoặc lần gửi trước đã xóa xong) ⇒ coi như xong
    if (!res.ok && res.error.status !== 404) return errorText(res.error);
    apply((items) => items.filter((x) => x.id !== b.id));
    setOpen(null);
    toast(t.removed);
    return null;
  }

  function choose(banner: Banner | null) {
    replacing.current = banner;
    input.current?.click();
  }

  function pick(file: File | undefined) {
    if (!file) return;
    if (!isImageFile(file)) return toast(BAD_IMAGE, undefined, "error");
    const banner = replacing.current;
    setOpen(banner ? { kind: "replace", file, banner } : { kind: "add", file });
  }

  const close = () => setOpen(null);
  const isFull = list !== null && list.items.length >= list.max_items;

  return (
    <>
      <p className="text-ui text-muted">{t.about}</p>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p id="banner-hint" className="min-w-0 flex-1 basis-60 text-ui text-muted">
          {isFull ? fill(t.full, { max: list.max_items }) : t.hint}
        </p>
        <Button onClick={() => choose(null)} disabled={!list || isFull} aria-describedby="banner-hint">
          <PlusIcon />
          {t.add}
        </Button>
      </div>
      <input
        ref={input}
        type="file"
        accept={IMAGE_ACCEPT}
        className="sr-only"
        tabIndex={-1}
        aria-hidden
        onChange={(e) => {
          pick(e.target.files?.[0]);
          e.target.value = ""; // chọn lại cùng tệp vẫn nhận
        }}
      />

      {hasFailed ? (
        <Alert variant="error">
          <span className="flex flex-wrap items-center gap-3">
            {t.loadError}
            <Button variant="secondary" onClick={() => void load()}>
              {t.retry}
            </Button>
          </span>
        </Alert>
      ) : null}
      {list && list.items.length === 0 ? <EmptyState icon={<ImageIcon size={24} />} title={t.emptyTitle} description={t.emptyBody} /> : null}
      {list && list.items.length > 0 ? (
        <ul aria-label={t.listLabel} className="divide-y border-t">
          {list.items.map((b, i) => (
            <BannerRow
              key={b.id}
              banner={b}
              isFirst={i === 0}
              isLast={i === list.items.length - 1}
              onToggle={() => void toggle(b)}
              onMove={(step) => void move(i, step)}
              onEdit={() => setOpen({ kind: "edit", banner: b })}
              onReplace={() => choose(b)}
              onRemove={() => setOpen({ kind: "remove", banner: b })}
              t={t}
            />
          ))}
        </ul>
      ) : null}
      {!list && !hasFailed ? <Skeleton className="h-40 w-full rounded-lg" /> : null}
      <p aria-live="polite" className="sr-only">
        {announce}
      </p>

      {open?.kind === "add" ? (
        <AddBannerDialog
          file={open.file}
          onClose={close}
          onSaved={() => {
            close();
            void load();
          }}
          onStale={() => void load()}
          t={t}
        />
      ) : null}
      {open?.kind === "edit" ? (
        <EditBannerDialog
          banner={open.banner}
          onClose={close}
          onSaved={(b) => {
            put(b);
            close();
          }}
          onStale={() => void load()}
          t={t}
        />
      ) : null}
      {open?.kind === "replace" ? (
        <CropDialog
          file={open.file}
          shape="wide"
          title={t.cropTitle}
          savedText={t.replaced}
          upload={async (file, crop) => {
            const res = await replaceBannerImage(open.banner.id, file, crop);
            if (!res.ok) {
              if (isStale(res.error)) void load();
              return res;
            }
            put(res.data);
            return { ...res, data: { avatar_url: res.data.image_url } };
          }}
          onClose={close}
          onSaved={close}
        />
      ) : null}
      {open?.kind === "remove" ? (
        <ConfirmDialog
          danger
          title={t.removeTitle}
          body={fill(t.removeBody, { name: open.banner.description })}
          cancelLabel={t.cancel}
          confirmLabel={t.removeConfirm}
          onClose={close}
          onConfirm={() => remove(open.banner)}
        />
      ) : null}
    </>
  );
}
