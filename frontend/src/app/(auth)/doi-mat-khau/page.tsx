import type { Metadata } from "next";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { Suspense } from "react";
import { type Dictionary, getDictionary } from "@/i18n/dictionaries";
import { adminSignInPath, getAdminSession, getCurrentUser } from "@/lib/api/server";
import { AuthCard, AuthFormSkeleton } from "../_components/auth-card";
import { ChangePasswordForm } from "./_components/change-password-form";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getDictionary()).changePassword.metaTitle, robots: { index: false, follow: false } };
}

// Đổi mật khẩu lần đầu (hội viên; Admin / nhân viên được giao mật khẩu); thiếu phiên thì proxy đã đưa về /dang-nhap
export default function ChangePasswordPage() {
  return (
    <Suspense fallback={<AuthCard><AuthFormSkeleton fields={2} /></AuthCard>}>
      <ChangePasswordCard />
    </Suspense>
  );
}

async function ChangePasswordCard() {
  const [dictionary, jar] = await Promise.all([getDictionary(), cookies()]);
  if (jar.has("admin_session")) return <AdminPasswordCard dictionary={dictionary} />;
  const user = await getCurrentUser();
  const t = dictionary.changePassword;
  return (
    <AuthCard title={t.title} description={t.description}>
      <ChangePasswordForm area="member" t={t} rules={dictionary.passwordRules} phone={user?.phone ?? null} />
    </AuthCard>
  );
}

// Admin / nhân viên còn mật khẩu được giao; đã đổi rồi thì vào khu quản trị
async function AdminPasswordCard({ dictionary }: { dictionary: Dictionary }) {
  const result = await getAdminSession().catch(() => null);
  const t = { ...dictionary.changePassword, ...dictionary.changePassword.handover };
  // Máy chủ bận: phiên có thể vẫn còn ⇒ mời thử lại, không đá về màn đăng nhập
  if (!result || (!result.ok && result.reason === "unavailable")) {
    return (
      <AuthCard title={t.title} description={t.errors.unavailable}>
        <a href="/doi-mat-khau" className="font-semibold text-primary focus-ring hover:underline">
          {t.retry}
        </a>
      </AuthCard>
    );
  }
  if (!result.ok) redirect(adminSignInPath(result.reason));
  if (!result.session.account.must_change_password) redirect("/admin");
  return (
    <AuthCard title={t.title} description={t.description}>
      <ChangePasswordForm area="admin" t={t} rules={dictionary.passwordRules} phone={null} />
    </AuthCard>
  );
}
