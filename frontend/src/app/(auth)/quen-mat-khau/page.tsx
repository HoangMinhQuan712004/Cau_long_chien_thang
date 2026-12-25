import type { Metadata } from "next";
import { Suspense } from "react";
import { getDictionary } from "@/i18n/dictionaries";
import { getBranding, getResetChannels } from "@/lib/api/server";
import { AuthCard, AuthFormSkeleton, forgotSteps } from "../_components/auth-card";
import { RequestForm } from "./_components/forgot-forms";

export async function generateMetadata(): Promise<Metadata> {
  const t = (await getDictionary()).forgot.request;
  return { title: t.metaTitle, robots: { index: false, follow: false } };
}

export default function ForgotPasswordPage() {
  return (
    <Suspense fallback={<AuthCard><AuthFormSkeleton /></AuthCard>}>
      <ForgotCard />
    </Suspense>
  );
}

async function ForgotCard() {
  const [{ forgot: t }, { phone: hotline }, channels] = await Promise.all([
    getDictionary(),
    getBranding(),
    getResetChannels(),
  ]);
  return (
    <AuthCard
      steps={forgotSteps(t, "phone", channels.length > 1)}
      title={t.request.title}
      // Không đọc được kênh ⇒ câu chung, không hứa gửi tới đâu
      description={t.request.description[channels.length === 1 ? channels[0] : "any"]}
    >
      <RequestForm t={t} hotline={hotline} channels={channels} />
    </AuthCard>
  );
}
