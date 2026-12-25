import type { Metadata } from "next";
import { Suspense } from "react";
import { getDictionary } from "@/i18n/dictionaries";
import { getResetChannels } from "@/lib/api/server";
import { AuthCard, AuthFormSkeleton, forgotSteps } from "../../_components/auth-card";
import { ResetForm } from "../_components/reset-form";

export async function generateMetadata(): Promise<Metadata> {
  const t = (await getDictionary()).forgot.reset;
  return { title: t.metaTitle, robots: { index: false, follow: false } };
}

export default function ResetPage() {
  return (
    <Suspense fallback={<AuthCard><AuthFormSkeleton /></AuthCard>}>
      <ResetCard />
    </Suspense>
  );
}

async function ResetCard() {
  const [dictionary, channels] = await Promise.all([getDictionary(), getResetChannels()]);
  const t = dictionary.forgot;
  return (
    <AuthCard
      steps={forgotSteps(t, "password", channels.length > 1)}
      title={t.reset.title}
      description={t.reset.description}
    >
      <ResetForm t={t} rules={dictionary.passwordRules} />
    </AuthCard>
  );
}
