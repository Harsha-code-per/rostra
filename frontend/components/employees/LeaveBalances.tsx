"use client";

import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { RostraApi } from "@/lib/api";
import type { LeaveBalance, LeaveWithAllowance } from "@/lib/types";
import { inputClass } from "@/components/shared/AuthShell";

const TYPES: [LeaveWithAllowance, string][] = [["PAID", "Paid"], ["SICK", "Sick"], ["CASUAL", "Casual"]];
const label = "block text-sm font-semibold text-slate-800 mb-1.5";

/** What one person has left this year, with a correction HR can explain. */
export function LeaveBalances({ employeeId }: { employeeId: string }) {
  const [balances, setBalances] = useState<Record<string, LeaveBalance> | null>(null);
  const [type, setType] = useState<LeaveWithAllowance>("PAID");
  const [days, setDays] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    RostraApi.getLeaveBalancesOf(employeeId).then(setBalances).catch((e) => setError(e instanceof Error ? e.message : "Could not load the leave balance"));
  }, [employeeId]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      setBalances(await RostraApi.adjustLeave(employeeId, type, Number(days), reason.trim()));
      setDays("");
      setReason("");
      toast.success("Leave balance changed");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not change the balance");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-labelledby="lb-title" className="mt-6 pt-5 border-t border-slate-200 text-sm text-slate-800">
      <h3 id="lb-title" className="font-bold text-slate-900 mb-3">Leave this year</h3>
      {error && <p role="alert" className="text-red-800">{error}</p>}
      {balances && (
        <>
          <dl className="grid grid-cols-3 gap-3 mb-4">
            {TYPES.map(([key, name]) => {
              const b = balances[key];
              const parts = [b.carried ? `${b.carried} carried over` : "", b.adjusted ? `${b.adjusted > 0 ? "+" : ""}${b.adjusted} corrected` : ""].filter(Boolean);
              return (
                <div key={key} className="p-3 rounded-2xl bg-slate-50 border border-slate-200">
                  <dt className="text-slate-600">{name}</dt>
                  <dd><strong>{b.remaining} of {b.allocated} left</strong>{parts.length > 0 && <span className="block text-slate-600">{parts.join(", ")}</span>}</dd>
                </div>
              );
            })}
          </dl>
          <form onSubmit={submit} className="grid grid-cols-2 sm:grid-cols-4 gap-3 items-end">
            <div>
              <label htmlFor="lb-type" className={label}>Leave type</label>
              <select id="lb-type" value={type} onChange={(e) => setType(e.target.value as LeaveWithAllowance)} className={inputClass}>{TYPES.map(([v, name]) => <option key={v} value={v}>{name}</option>)}</select>
            </div>
            <div>
              <label htmlFor="lb-days" className={label}>Days to add</label>
              <input id="lb-days" type="number" step={0.5} min={-366} max={366} required value={days} onChange={(e) => setDays(e.target.value)} aria-describedby="lb-hint" className={inputClass} />
            </div>
            <div className="col-span-2">
              <label htmlFor="lb-reason" className={label}>Reason</label>
              <input id="lb-reason" required minLength={3} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
            </div>
            <p id="lb-hint" className="col-span-2 sm:col-span-3 text-slate-600">For days brought from an earlier system. Use a minus sign to take days away.</p>
            <button type="submit" disabled={busy} className="col-span-2 sm:col-span-1 px-4 py-2.5 rounded-xl bg-slate-100 hover:bg-slate-200 disabled:opacity-60 font-bold focus-visible:outline-2 focus-visible:outline-cyan-600">{busy ? "Saving…" : "Correct balance"}</button>
          </form>
        </>
      )}
    </section>
  );
}
