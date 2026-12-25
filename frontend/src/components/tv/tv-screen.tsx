"use client";

import { useSearchParams } from "next/navigation";
import { useCallback, useState } from "react";
import { SiteLogo } from "@/components/site-logo";
import { cn } from "@/lib/cn";
import { TvRanking } from "./tv-ranking";
import { useArrowFocus, useDailyReload, useIdleCursor, useKeepAwake } from "./use-kiosk";

// /tv (người dùng 23/12, đổi 25/12): màn hình tivi ở sân, thường trực hiện Bảng xếp hạng như khu hội viên; có kỷ lục mới thì
// chúc mừng + phát video rồi quay về bảng. Không đăng nhập nhưng cần mã trong link (`?ma=`, Admin lấy ở Quản trị → Kỷ lục):
// thiếu / sai mã ⇒ màn báo, không gọi lại. Không menu, lỗi mạng không hiện lên màn.

type Brand = { name: string; logoUrl: string | null };

export function TvScreen(brand: Brand) {
  const code = useSearchParams().get("ma")?.trim() ?? "";
  const [denied, setDenied] = useState(false);
  const deny = useCallback(() => setDenied(true), []);
  const cursorIdle = useIdleCursor();
  useArrowFocus();
  useKeepAwake();
  useDailyReload();
  return (
    <main data-tv className={cn("fixed inset-0 overflow-hidden bg-black", cursorIdle && "cursor-none **:cursor-none!")}>
      {code && !denied ? <TvRanking {...brand} code={code} onDenied={deny} /> : <TvIdle {...brand} notice="Link màn hình TV không đúng. Lấy link ở Quản trị → Kỷ lục." />}
    </main>
  );
}

/** Màn chỉ có logo và tên sân: trang đang dựng, hoặc link sai (`notice`). */
export function TvIdle({ name, logoUrl, notice }: Brand & { notice?: string }) {
  return (
    <div className="absolute inset-0 flex flex-col items-center justify-center gap-[4vh] bg-[#06180f] px-8 text-center text-surface">
      <SiteLogo url={logoUrl} className="size-[22vh] rounded-[3vh]! [&_svg]:size-3/5" />
      <p className="text-[clamp(1.75rem,6vh,6rem)] leading-tight font-extrabold text-balance">{name}</p>
      {notice ? <p className="text-[clamp(1rem,3vh,2.5rem)] text-balance text-surface/80">{notice}</p> : null}
    </div>
  );
}
