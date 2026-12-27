"use client";

import React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { useAuth } from "@/lib/auth-context";
import { takeConnect } from "@/lib/connect";
import type { UserSession } from "@/lib/types";
import { AuthShell } from "@/components/shared/AuthShell";
import { SignInForm } from "@/components/shared/SignInForm";

export default function LoginPage() {
  const router = useRouter();
  const { logout } = useAuth();

  const enter = (session: UserSession) => {
    if (session.role === "SUPER_ADMIN") {
      logout();
      toast.error("Platform staff sign in at /platform-admin/login.");
    } else if (session.mustChangePassword) router.push("/force-password-reset");
    else router.push(takeConnect() ?? (session.role === "EMPLOYEE" ? "/dashboard/employee" : "/dashboard/admin"));
  };

  return (
    <AuthShell
      title="Welcome back"
      subtitle="Sign in to your Rostra workspace"
      footer={
        <Link href="/contact" className="text-cyan-800 hover:underline font-semibold">
          Need a workspace? Talk to us
        </Link>
      }
    >
      <SignInForm emailLabel="Work email" onSignedIn={enter} />
    </AuthShell>
  );
}
