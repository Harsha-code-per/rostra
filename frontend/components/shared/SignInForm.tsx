"use client";

import React, { useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { UserSession } from "@/lib/types";
import { inputClass, primaryBtn } from "./AuthShell";

const CODE_REQUIRED = 428;

/** Email and password, then the authenticator code for accounts that use one. */
export function SignInForm({ emailLabel, onSignedIn }: { emailLabel: string; onSignedIn: (session: UserSession) => void }) {
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState<string | null>(null); // null until the server asks for it
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      onSignedIn(await login(email.trim(), password, code || undefined));
    } catch (err) {
      const wantsCode = err instanceof ApiError && err.status === CODE_REQUIRED;
      if (wantsCode) setCode("");
      if (!wantsCode || code !== null) toast.error(err instanceof Error ? err.message : "Sign in failed");
    } finally {
      setBusy(false);
    }
  };

  if (code !== null) {
    return (
      <form onSubmit={submit} className="flex flex-col gap-4">
        <div>
          <label htmlFor="code" className="block text-slate-800 font-semibold text-sm mb-1.5">Code from your authenticator app</label>
          <input id="code" autoFocus autoComplete="one-time-code" required maxLength={30} aria-describedby="code-help" value={code} onChange={(e) => setCode(e.target.value)} className={inputClass} />
          <p id="code-help" className="mt-1.5 text-sm text-slate-600">Lost your phone? Enter one of your recovery codes instead, or ask HR to turn two-step sign-in off for you.</p>
        </div>
        <button type="submit" disabled={busy} className={primaryBtn}>{busy ? "Signing in…" : "Sign in"}</button>
        <button type="button" onClick={() => { setCode(null); setPassword(""); }} className="text-sm font-semibold text-cyan-800 hover:underline focus-visible:outline-2 focus-visible:outline-cyan-600">Use another account</button>
      </form>
    );
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <div>
        <label htmlFor="email" className="block text-slate-800 font-semibold text-sm mb-1.5">{emailLabel}</label>
        <input id="email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" className={inputClass} />
      </div>
      <div>
        <div className="flex items-center justify-between mb-1.5">
          <label htmlFor="password" className="block text-slate-800 font-semibold text-sm">Password</label>
          <Link href="/forgot-password" className="text-xs text-cyan-800 hover:underline">Forgot password?</Link>
        </div>
        <input id="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} className={inputClass} />
      </div>
      <button type="submit" disabled={busy} className={primaryBtn}>{busy ? "Signing in…" : "Sign in"}</button>
    </form>
  );
}
