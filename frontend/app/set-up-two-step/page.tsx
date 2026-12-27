"use client";

import React, { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { takeConnect } from "@/lib/connect";
import { AuthShell } from "@/components/shared/AuthShell";
import { TwoStepCard } from "@/components/shared/TwoStepCard";

/** For people whose company requires two-step sign-in and who have not set it up. */
export default function SetUpTwoStepPage() {
  const router = useRouter();
  const { user, isLoading, logout, twoStepDone } = useAuth();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/login");
  }, [isLoading, user, router]);

  const goOn = () => {
    twoStepDone();
    router.push(takeConnect() ?? (user?.role === "EMPLOYEE" ? "/dashboard/employee" : "/dashboard/admin"));
  };

  return (
    <AuthShell
      title="Protect your account"
      subtitle="Your company asks everyone to sign in with a password and a code from their phone. It takes about a minute."
      footer={<button onClick={logout} className="font-semibold text-cyan-800 hover:underline focus-visible:outline-2 focus-visible:outline-cyan-600">Sign out</button>}
    >
      {user && <TwoStepCard onEnabled={goOn} />}
    </AuthShell>
  );
}
