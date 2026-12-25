import type { Metadata } from "next";
import { Suspense } from "react";
import { getDictionary } from "@/i18n/dictionaries";
import { getBranding, getResetChannels } from "@/lib/api/server";
import { AuthCard, AuthFormSkeleton, forgotSteps } from "../../_components/auth-card";
import { VerifyForm } from "../_components/forgot-forms";

export async function generateMetadata(): Promise<Metadata> {
  const t = (await getDictionary()).forgot.verify;
  return { title: t.metaTitle, robots: { index: false, follow: false } };
}

export default function VerifyPage() {
  return (
    <Suspense fallback={<AuthCard><AuthFormSkeleton /></AuthCard>}>
      <VerifyCard />
    </Suspense>
  );
}

async function VerifyCard() {
  const [{ forgot: t }, { phone: hotline }, channels] = await Promise.all([
    getDictionary(),
    getBranding(),
    getResetChannels(),
  ]);
  return (
    <AuthCard steps={forgotSteps(t, "code", channels.length > 1)} title={t.verify.title}>
      <VerifyForm t={t} hotline={hotline} hasChoice={channels.length > 1} />
    </AuthCard>
  );
}
