import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";
import { getDictionary } from "@/i18n/dictionaries";
import { getBranding, getResetChannels } from "@/lib/api/server";
import { AuthCard, AuthFormSkeleton, forgotSteps } from "../../_components/auth-card";
import { ChannelForm } from "../_components/channel-form";

export async function generateMetadata(): Promise<Metadata> {
  const t = (await getDictionary()).forgot.channel;
  return { title: t.metaTitle, robots: { index: false, follow: false } };
}

export default function ChannelPage() {
  return (
    <Suspense fallback={<AuthCard><AuthFormSkeleton fields={2} /></AuthCard>}>
      <ChannelCard />
    </Suspense>
  );
}

async function ChannelCard() {
  const [{ forgot: t }, { phone: hotline }, channels] = await Promise.all([
    getDictionary(),
    getBranding(),
    getResetChannels(),
  ]);
  // Không có gì để chọn (chỉ một kênh, hoặc kênh kia vừa tắt) ⇒ nhập SĐT là gửi mã luôn
  if (channels.length < 2) redirect("/quen-mat-khau");
  return (
    <AuthCard steps={forgotSteps(t, "channel", true)} title={t.channel.title}>
      <ChannelForm t={t} hotline={hotline} />
    </AuthCard>
  );
}
