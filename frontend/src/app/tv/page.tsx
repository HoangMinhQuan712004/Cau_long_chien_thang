import type { Metadata } from "next";
import { Suspense } from "react";
import { TvIdle, TvScreen } from "@/components/tv/tv-screen";
import { getBranding } from "@/lib/api/server";

// Màn hình tivi ở sân: ngoài (public) và hoi-vien nên không có menu, chân trang, nút đăng nhập. Không link từ menu nào.
// referrer: link có mã (`?ma=`) không lọt sang trang khác; đặt cả ở đây vì Caddy cũng gửi header Referrer-Policy của nó.
export const metadata: Metadata = { title: "Màn hình TV", robots: { index: false, follow: false }, referrer: "no-referrer" };

export default async function Page() {
  const { name, logo_url: logoUrl } = await getBranding();
  return (
    <Suspense fallback={<main data-tv className="fixed inset-0 bg-black"><TvIdle name={name} logoUrl={logoUrl} /></main>}>
      <TvScreen name={name} logoUrl={logoUrl} />
    </Suspense>
  );
}
