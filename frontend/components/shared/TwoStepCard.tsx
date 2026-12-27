"use client";

import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { RostraApi } from "@/lib/api";
import { Dialog } from "./Dialog";
import { inputClass, primaryBtn } from "./AuthShell";

type Setup = Awaited<ReturnType<typeof RostraApi.setUpTwoStep>>;

/** Turning two-step sign-in on (password, scan, confirm, recovery codes) and off, for the signed-in person. */
export function TwoStepCard({ onEnabled }: { onEnabled?: () => void }) {
  const [on, setOn] = useState<boolean | null>(null);
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [setup, setSetup] = useState<Setup | null>(null);
  const [recovery, setRecovery] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    RostraApi.getTwoStep().then(setOn).catch(() => undefined); // the card stays hidden; the page shows its own error
  }, []);

  const close = () => {
    if (recovery) onEnabled?.();
    setOpen(false);
    setPassword("");
    setCode("");
    setSetup(null);
    setRecovery(null);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      if (on) {
        await RostraApi.disableTwoStep(password, code);
        setOn(false);
        toast.success("Two-step sign-in is off");
        close();
      } else if (!setup) setSetup(await RostraApi.setUpTwoStep(password));
      else {
        setRecovery(await RostraApi.enableTwoStep(code));
        setOn(true);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const copy = () =>
    navigator.clipboard.writeText(recovery!.join("\n")).then(
      () => toast.success("Copied"),
      () => toast.error("Copy failed. Select the codes and copy them.")
    );

  if (on === null) return null;
  const passwordField = (
    <div>
      <label htmlFor="ts-password" className="block text-sm font-semibold text-slate-800 mb-1.5">Your password</label>
      <input id="ts-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} className={inputClass} />
    </div>
  );
  const codeField = (
    <div>
      <label htmlFor="ts-code" className="block text-sm font-semibold text-slate-800 mb-1.5">Code from the app</label>
      <input id="ts-code" autoComplete="one-time-code" required maxLength={30} value={code} onChange={(e) => setCode(e.target.value)} className={inputClass} />
    </div>
  );
  return (
    <section aria-labelledby="two-step" className="rounded-3xl p-6 bg-white border border-slate-200 shadow-sm flex flex-wrap items-center justify-between gap-4">
      <div className="max-w-xl">
        <h2 id="two-step" className="text-sm font-bold">Two-step sign-in is {on ? "on" : "off"}</h2>
        <p className="text-sm text-slate-600">{on ? "Signing in takes your password and a code from your phone." : "Add a code from your phone, so a stolen password is not enough to get in."}</p>
      </div>
      <button onClick={() => setOpen(true)} className="px-4 py-2.5 rounded-xl bg-white hover:bg-slate-50 border border-slate-300 text-sm font-bold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600">{on ? "Turn off" : "Turn on"}</button>

      {open && recovery && (
        <Dialog title="Save your recovery codes" description="Each one works once, if you lose your phone. They are not shown again." onClose={close}>
          <ul className="grid grid-cols-2 gap-2 p-4 rounded-2xl bg-slate-50 border border-slate-200 font-mono text-sm">{recovery.map((c) => <li key={c}>{c}</li>)}</ul>
          <div className="mt-4 flex justify-end gap-2.5">
            <button onClick={copy} className="px-4 py-2.5 rounded-xl bg-slate-100 hover:bg-slate-200 font-semibold text-sm focus-visible:outline-2 focus-visible:outline-cyan-600">Copy</button>
            <button onClick={close} className="px-5 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-bold text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600">I saved them</button>
          </div>
        </Dialog>
      )}
      {open && !recovery && (
        <Dialog title={on ? "Turn off two-step sign-in" : "Turn on two-step sign-in"} description={setup ? "Scan this with Google Authenticator, Microsoft Authenticator or any similar app." : "Confirm it is you first."} onClose={close}>
          <form onSubmit={submit} className="flex flex-col gap-4">
            {setup ? (
              <>
                {/* eslint-disable-next-line @next/next/no-img-element -- a small inline image made by the API */}
                <img src={setup.qr} alt="QR code for your authenticator app" className="mx-auto h-48 w-48" />
                <p className="text-sm text-slate-700">On this phone? <a href={setup.uri} className="font-semibold text-cyan-800 underline">Open your authenticator app</a>, or type this key into it: <span className="font-mono break-all select-all">{setup.secret}</span></p>
                {codeField}
              </>
            ) : (
              <>
                {passwordField}
                {on && codeField}
              </>
            )}
            <button type="submit" disabled={busy} className={primaryBtn}>{busy ? "Checking…" : on ? "Turn off" : setup ? "Turn on" : "Continue"}</button>
          </form>
        </Dialog>
      )}
    </section>
  );
}
