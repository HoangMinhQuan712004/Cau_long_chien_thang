import type { Metadata } from "next";
import { CourtVideos } from "@/components/court-videos/court-videos";
import { PageBanner } from "@/components/member-area/page-banner";

export const metadata: Metadata = { title: "Xem lại video" };

export default function Page() {
  return (
    <>
      <PageBanner title="Xem lại video" subtitle="Trận đấu và các cú đập nhanh, theo sân và khung giờ" compact />
      <div className="mx-auto w-full max-w-6xl px-4 py-6 sm:py-8">
        <CourtVideos />
      </div>
    </>
  );
}
