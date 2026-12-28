import type { Metadata } from "next";
import { Suspense } from "react";
import { Card } from "@/components/ui/card";
import { getDictionary } from "@/i18n/dictionaries";
import { adminPerms } from "@/lib/api/server";
import { can } from "../../_components/forbidden";
import { SettingsShell, SettingsSkeleton } from "../_components/settings-nav";
import { BannerManager } from "./_components/banner-manager";

// Ảnh quảng cáo ở Tổng quan hội viên (chỉ Admin, quyền settings.site)

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getDictionary()).settingsPage.items.banners.label, robots: { index: false, follow: false } };
}

export default function SiteBannersPage() {
  return (
    <Suspense fallback={<SettingsSkeleton />}>
      <SiteBanners />
    </Suspense>
  );
}

async function SiteBanners() {
  const [{ siteBanners: t, settingsPage, adminNav }, perms] = await Promise.all([getDictionary(), adminPerms()]);
  // Thiếu quyền ⇒ chỉ dòng báo (backend vẫn chặn: 403)
  if (!can(perms, "settings.site")) return <p className="text-muted">{adminNav.noPermission}</p>;
  return (
    <SettingsShell perms={perms} active="banners" t={settingsPage}>
      <Card className="flex flex-col gap-4 p-4 lg:p-6">
        <BannerManager t={t} />
      </Card>
    </SettingsShell>
  );
}
