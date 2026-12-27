"use client";

import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { RostraApi } from "@/lib/api";
import type { PayDetails as Details } from "@/lib/types";
import { inputClass } from "@/components/shared/AuthShell";

const FIELDS: [keyof Details, string][] = [["pan", "PAN"], ["uan", "UAN (provident fund)"], ["bankAccount", "Bank account number"], ["bankIfsc", "IFSC"]];

/** Bank and tax details. Everyone sees them masked; only HR can replace them. */
export function PayDetails({ employeeId, canEdit }: { employeeId: string; canEdit: boolean }) {
  const [saved, setSaved] = useState<Details | null>(null);
  const [draft, setDraft] = useState<Partial<Details>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    RostraApi.getPayDetails(employeeId).then(setSaved).catch((e) => setError(e instanceof Error ? e.message : "Could not load the bank and tax details"));
  }, [employeeId]);

  const typed = Object.fromEntries(Object.entries(draft).filter(([, v]) => v?.trim()));
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      setSaved(await RostraApi.updatePayDetails(employeeId, typed));
      setDraft({});
      toast.success("Bank and tax details saved");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not save the details");
    } finally {
      setBusy(false);
    }
  };

  if (error) return <p role="alert" className="text-sm text-red-800">{error}</p>;
  if (!saved) return <p role="status" className="text-sm text-slate-600">Loading…</p>;
  if (!canEdit)
    return (
      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
        {FIELDS.map(([key, name]) => (
          <div key={key}><dt className="text-slate-600">{name}</dt><dd className="font-semibold text-slate-900">{saved[key] ?? "Not saved yet"}</dd></div>
        ))}
      </dl>
    );
  return (
    <form onSubmit={submit} className="grid grid-cols-1 sm:grid-cols-2 gap-3">
      {FIELDS.map(([key, name]) => (
        <div key={key}>
          <label htmlFor={`pd-${key}`} className="block text-sm font-semibold text-slate-800 mb-1.5">{name}</label>
          <input id={`pd-${key}`} autoComplete="off" maxLength={24} value={draft[key] ?? ""} onChange={(e) => setDraft((d) => ({ ...d, [key]: e.target.value }))} aria-describedby={`pd-${key}-now`} className={`${inputClass} font-mono`} />
          <p id={`pd-${key}-now`} className="mt-1 text-sm text-slate-600">{saved[key] ? `Saved: ${saved[key]}` : "Not saved yet"}</p>
        </div>
      ))}
      <p className="text-sm text-slate-600">Kept encrypted. Fill in only what changes. The person is told about every change.</p>
      <button type="submit" disabled={busy || !Object.keys(typed).length} className="self-start px-4 py-2.5 rounded-xl bg-slate-100 hover:bg-slate-200 disabled:opacity-60 text-sm font-bold focus-visible:outline-2 focus-visible:outline-cyan-600">{busy ? "Saving…" : "Save details"}</button>
    </form>
  );
}
