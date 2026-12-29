import type { Metadata } from "next";
import { CourtVideos } from "@/components/court-videos/court-videos";
import { PageHeader } from "@/components/ui/page-header";

// Mọi tài khoản quản trị đều xem được (backend chỉ yêu cầu đăng nhập). Layout admin đã đặt noindex.
export const metadata: Metadata = { title: "Xem lại video" };

export default function AdminCourtVideosPage() {
  return (
    <div className="space-y-4">
      <PageHeader title="Xem lại video" description="Trận đấu và các cú đập nhanh, theo sân và khung giờ" />
      <CourtVideos />
    </div>
  );
}
