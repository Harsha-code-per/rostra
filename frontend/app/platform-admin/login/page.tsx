"use client";

import React from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { useAuth } from "@/lib/auth-context";
import type { UserSession } from "@/lib/types";
import { AuthShell } from "@/components/shared/AuthShell";
import { SignInForm } from "@/components/shared/SignInForm";

export default function PlatformAdminLoginPage() {
  const router = useRouter();
  const { logout } = useAuth();

  const enter = (session: UserSession) => {
    if (session.role === "SUPER_ADMIN") return router.push("/platform-admin");
    logout();
    toast.error("This portal is restricted to Rostra platform staff.");
  };

  return (
    <AuthShell title="Platform console" subtitle="Rostra staff only">
      <SignInForm emailLabel="Email" onSignedIn={enter} />
    </AuthShell>
  );
}
