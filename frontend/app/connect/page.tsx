"use client";

import React, { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AuthShell, primaryBtn } from "@/components/shared/AuthShell";
import { RostraApi } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { rememberConnect } from "@/lib/connect";
import type { ConnectPreview } from "@/lib/types";

/** Where an AI assistant sends people to ask for access to their account. */
function Connect() {
  const router = useRouter();
  const request = useSearchParams().get("request") ?? "";
  const { user, isLoading, logout } = useAuth();
  const [preview, setPreview] = useState<ConnectPreview | null>(null);
  const [mayChange, setMayChange] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(request ? null : "Open this page from your assistant.");
  const fail = (e: unknown) => setError(e instanceof Error ? e.message : "That did not work");

  useEffect(() => {
    if (isLoading || !request) return;
    if (!user || user.mustChangePassword) {
      rememberConnect(request);
      router.replace(user ? "/force-password-reset" : "/login");
      return;
    }
    RostraApi.previewConnection(request).then(setPreview).catch(fail);
  }, [isLoading, user, request, router]);

  const decide = async (approve: boolean) => {
    setBusy(true);
    setError(null);
    try {
      window.location.assign(await RostraApi.decideConnection(request, approve, mayChange));
    } catch (e) {
      fail(e);
      setBusy(false);
    }
  };

  if (error && !preview) {
    return <AuthShell title="This did not work" footer={<Link href="/login" className="font-semibold text-cyan-800 hover:underline">Go to Rostra</Link>}><p role="alert" className="text-center text-sm text-slate-700">{error}</p></AuthShell>;
  }
  if (!preview || !user) return <AuthShell title="Connect an assistant"><p role="status" className="text-center text-sm text-slate-600">Loading…</p></AuthShell>;
  if (!preview.allowed) {
    return (
      <AuthShell title="Not turned on yet" footer={<Link href="/login" className="font-semibold text-cyan-800 hover:underline">Go to Rostra</Link>}>
        <p className="text-center text-sm text-slate-700">Your company has not turned on connected assistants for you. An admin can do that under Settings.</p>
      </AuthShell>
    );
  }
  return (
    <AuthShell
      title={`Connect ${preview.app}?`}
      subtitle={`Signed in as ${user.email}`}
      footer={<button type="button" onClick={() => { rememberConnect(request); logout(); }} className="font-semibold text-cyan-800 hover:underline focus-visible:outline-2 focus-visible:outline-cyan-600">Use another account</button>}
    >
      <div className="flex flex-col gap-4 text-sm text-slate-800">
        <p>It will be able to see in Rostra what you can see yourself{user.role === "EMPLOYEE" ? ": your pay, leave and attendance, and the staff directory." : ", including the pay, leave and attendance of your colleagues."} What it reads is sent to the company behind that assistant.</p>
        <p className="rounded-2xl border border-amber-300 bg-amber-50 p-4 text-amber-950">
          Access goes to <strong className="break-all">{preview.sendsTo}</strong>. The app chose its own name, so check this address. If you did not start this yourself just now, do not allow it.
        </p>
        {preview.wantsChange && (
          <label className="flex gap-3">
            <input type="checkbox" checked={mayChange} onChange={(e) => setMayChange(e.target.checked)} className="mt-0.5 h-5 w-5 shrink-0 accent-slate-900" />
            <span><strong className="block text-slate-900">It may also make changes for me</strong>{user.role === "EMPLOYEE" ? "Ask for leave and cancel it." : "Ask for leave, cancel it, and approve or reject requests."}</span>
          </label>
        )}
        {error && <p role="alert" className="rounded-2xl border border-red-200 bg-red-50 p-3 text-red-800">{error}</p>}
        <button type="button" onClick={() => decide(true)} disabled={busy} className={primaryBtn}>{busy ? "One moment…" : "Allow"}</button>
        <button type="button" onClick={() => decide(false)} disabled={busy} className="w-full rounded-xl border border-slate-300 py-3 text-sm font-bold text-slate-900 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600">Do not allow</button>
        <p className="text-slate-600">You can disconnect it at any time on your profile.</p>
      </div>
    </AuthShell>
  );
}

export default function ConnectPage() {
  return <Suspense><Connect /></Suspense>;
}
