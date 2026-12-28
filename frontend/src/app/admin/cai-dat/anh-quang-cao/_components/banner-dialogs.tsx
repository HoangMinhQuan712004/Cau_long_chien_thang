"use client";

import { useId, useState } from "react";
import { CROP_VIEW, CropFrame, CropZoom, useCropArea } from "@/components/member-area/crop-area";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, fieldErrorId } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { Switch } from "@/components/ui/switch";
import type { Dictionary } from "@/i18n/dictionaries";
import { errorText, type WriteResult } from "@/lib/api/write";
import { toast } from "@/lib/feedback";
import { BAD_IMAGE } from "@/lib/image-file";
import { addBanner, type Banner, type BannerValues, editBanner, fieldErrors, isStale, isUnsure } from "./banner-requests";

type T = Dictionary["siteBanners"];
type Errors = Partial<BannerValues>;

// Khớp backend modules/site_banners
const MAX_DESCRIPTION = 150;
const MAX_LINK = 500;

function BannerFields({ values, errors, disabled, onChange, t }: { values: BannerValues; errors: Errors; disabled: boolean; onChange: (v: BannerValues) => void; t: T }) {
  const ids = { description: useId(), link: useId() };
  const invalid = (key: keyof BannerValues) => (errors[key] ? { "aria-invalid": true, "aria-describedby": fieldErrorId(ids[key]) } : {});
  return (
    <>
      <Field label={t.description} htmlFor={ids.description} error={errors.description} hint={t.descriptionHint} required>
        <Input
          id={ids.description}
          value={values.description}
          maxLength={MAX_DESCRIPTION}
          required
          disabled={disabled}
          onChange={(e) => onChange({ ...values, description: e.target.value })}
          {...invalid("description")}
        />
      </Field>
      <Field label={t.link} htmlFor={ids.link} error={errors.link} hint={t.linkHint}>
        <Input
          id={ids.link}
          inputMode="url"
          autoCapitalize="none"
          spellCheck={false}
          value={values.link}
          maxLength={MAX_LINK}
          disabled={disabled}
          onChange={(e) => onChange({ ...values, link: e.target.value })}
          {...invalid("link")}
        />
      </Field>
    </>
  );
}

/** Phần chung của hộp Thêm / Sửa: giá trị ô, kiểm mô tả, gửi, đưa lỗi server về đúng ô; danh sách có thể đã khác ⇒ `onStale`. */
function useBannerForm(initial: BannerValues, onStale: () => void, t: T) {
  const [values, setValues] = useState(initial);
  const [errors, setErrors] = useState<Errors>({});
  const [formError, setFormError] = useState("");
  const [imageError, setImageError] = useState("");
  const [isBusy, setIsBusy] = useState(false);

  async function submit(send: () => Promise<WriteResult<Banner>>, onDone: (b: Banner) => void) {
    if (isBusy) return;
    const isMissing = !values.description.trim();
    setErrors(isMissing ? { description: t.errDescription } : {});
    setFormError("");
    setImageError("");
    if (isMissing) return;
    setIsBusy(true);
    const res = await send();
    setIsBusy(false);
    if (res.ok) return onDone(res.data);
    const byField = fieldErrors(res.error);
    if (byField.description || byField.link) setErrors(byField);
    else if (res.error.code === "E-HV-13") setImageError(res.error.message);
    else setFormError(errorText(res.error));
    if (isStale(res.error)) onStale();
    return res.error;
  }

  return { values, setValues, errors, formError, setFormError, imageError, isBusy, submit };
}

function Footer({ isBusy, isBlocked = false, label, onClose, onSubmit, t }: { isBusy: boolean; isBlocked?: boolean; label: string; onClose: () => void; onSubmit: () => void; t: T }) {
  return (
    <>
      <Button variant="secondary" onClick={onClose} disabled={isBusy}>
        {t.cancel}
      </Button>
      <Button onClick={onSubmit} loading={isBusy} disabled={isBlocked}>
        {isBusy ? t.saving : label}
      </Button>
    </>
  );
}

/** Thêm ảnh: cắt 2:1, mô tả, link, bật ngay hay không – gửi một lần. */
export function AddBannerDialog({ file, onClose, onSaved, onStale, t }: {
  file: File;
  onClose: () => void;
  onSaved: (b: Banner) => void;
  onStale: () => void;
  t: T;
}) {
  const area = useCropArea(file, CROP_VIEW.wide);
  const form = useBannerForm({ description: "", link: "" }, onStale, t);
  const [isActive, setIsActive] = useState(true);
  const switchId = useId();
  const imageError = area.isBroken ? BAD_IMAGE : form.imageError;

  async function submit() {
    if (!area.isReady) return;
    const error = await form.submit(
      () => addBanner(file, area.crop(), form.values, isActive),
      (b) => {
        toast(t.added);
        onSaved(b);
      },
    );
    // Đứt mạng giữa chừng: có thể đã thêm xong
    if (error && isUnsure(error)) form.setFormError(t.addUnsure);
  }

  return (
    <Modal open locked={form.isBusy} onClose={onClose} title={t.addTitle} footer={<Footer isBusy={form.isBusy} isBlocked={!area.isReady} label={t.add} onClose={onClose} onSubmit={() => void submit()} t={t} />}>
      {form.formError ? <Alert variant="error">{form.formError}</Alert> : null}
      <div className="flex flex-col items-center gap-3">
        <CropFrame area={area} />
        {imageError ? (
          <p role="alert" className="text-ui text-danger">
            {imageError}
          </p>
        ) : (
          <p className="text-ui text-muted">{t.hint}</p>
        )}
        <CropZoom area={area} />
      </div>
      <BannerFields values={form.values} errors={form.errors} disabled={form.isBusy} onChange={form.setValues} t={t} />
      <div className="flex items-center justify-between gap-3">
        <label htmlFor={switchId} className="text-sm font-medium">
          {t.showNow}
        </label>
        <Switch id={switchId} checked={isActive} disabled={form.isBusy} onChange={setIsActive} />
      </div>
    </Modal>
  );
}

/** Sửa mô tả và link (đổi ảnh là nút riêng ở danh sách). */
export function EditBannerDialog({ banner, onClose, onSaved, onStale, t }: { banner: Banner; onClose: () => void; onSaved: (b: Banner) => void; onStale: () => void; t: T }) {
  const form = useBannerForm({ description: banner.description, link: banner.link ?? "" }, onStale, t);
  const submit = () =>
    form.submit(
      () => editBanner(banner.id, form.values),
      (b) => {
        toast(t.saved);
        onSaved(b);
      },
    );
  return (
    <Modal open locked={form.isBusy} onClose={onClose} title={t.editTitle} footer={<Footer isBusy={form.isBusy} label={t.save} onClose={onClose} onSubmit={() => void submit()} t={t} />}>
      {form.formError ? <Alert variant="error">{form.formError}</Alert> : null}
      <BannerFields values={form.values} errors={form.errors} disabled={form.isBusy} onChange={form.setValues} t={t} />
    </Modal>
  );
}
