import { IconButton } from "@/components/ui/icon-button";
import { ArrowDownIcon, ArrowUpIcon, ImageIcon, PencilIcon, TrashIcon } from "@/components/ui/icons";
import { Switch } from "@/components/ui/switch";
import type { Dictionary } from "@/i18n/dictionaries";
import { cn } from "@/lib/cn";
import { fill } from "@/lib/format";
import type { Banner } from "./banner-requests";

type Props = {
  banner: Banner;
  isFirst: boolean;
  isLast: boolean;
  onToggle: () => void;
  onMove: (step: -1 | 1) => void;
  onEdit: () => void;
  onReplace: () => void;
  onRemove: () => void;
  t: Dictionary["siteBanners"];
};

/** Một ảnh quảng cáo: ảnh nhỏ, mô tả, link; hàng nút nằm dưới. */
export function BannerRow({ banner, isFirst, isLast, onToggle, onMove, onEdit, onReplace, onRemove, t }: Props) {
  const name = { name: banner.description };
  return (
    <li className="flex flex-col gap-3 py-4">
      <div className="flex items-center gap-3">
        {/* eslint-disable-next-line @next/next/no-img-element -- ảnh đã được server cắt và thu nhỏ; URL có ?v= theo etag */}
        <img
          src={banner.image_url}
          alt=""
          width={128}
          height={64}
          loading="lazy"
          className={cn("aspect-2/1 w-28 shrink-0 rounded-lg bg-background object-cover ring-1 ring-border sm:w-32", !banner.is_active && "opacity-50")}
        />
        <div className="flex min-w-0 flex-col gap-0.5">
          <p className="line-clamp-2 text-sm font-semibold break-words">{banner.description}</p>
          <p className="truncate text-ui text-muted">{banner.link ?? t.noLink}</p>
        </div>
      </div>
      <div className="flex items-center gap-3">
        <span className="mr-auto flex items-center gap-2">
          <Switch checked={banner.is_active} onChange={onToggle} aria-label={fill(t.toggle, name)} />
          <span aria-hidden className="hidden text-ui text-muted sm:inline">
            {banner.is_active ? t.shown : t.hidden}
          </span>
        </span>
        <IconButton icon={<ArrowUpIcon />} label={fill(t.moveUp, name)} disabled={isFirst} onClick={() => onMove(-1)} />
        <IconButton icon={<ArrowDownIcon />} label={fill(t.moveDown, name)} disabled={isLast} onClick={() => onMove(1)} />
        <IconButton icon={<PencilIcon />} label={fill(t.edit, name)} onClick={onEdit} />
        <IconButton icon={<ImageIcon />} label={fill(t.replace, name)} onClick={onReplace} />
        <IconButton icon={<TrashIcon />} label={fill(t.remove, name)} variant="danger" onClick={onRemove} />
      </div>
    </li>
  );
}
