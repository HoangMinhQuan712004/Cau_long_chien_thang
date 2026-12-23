import type { Metadata } from "next";
import { TvScreen } from "@/components/tv/tv-screen";
import { getBranding } from "@/lib/api/server";

// Màn hình tivi ở sân: ngoài (public) và hoi-vien nên không có menu, chân trang, nút đăng nhập. Không link từ menu nào.
export const metadata: Metadata = { title: "Màn hình TV", robots: { index: false, follow: false } };

export default async function Page() {
  const { name, logo_url: logoUrl } = await getBranding();
  return <TvScreen name={name} logoUrl={logoUrl} />;
}
