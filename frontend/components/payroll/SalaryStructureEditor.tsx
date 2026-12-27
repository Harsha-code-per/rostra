"use client";

import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Save } from "lucide-react";
import type { PayBreakdown } from "@/lib/types";
import { RostraApi } from "@/lib/api";
import { formatCurrency, thisMonth } from "@/lib/utils";
import { Dialog } from "@/components/shared/Dialog";
import { inputClass } from "@/components/shared/AuthShell";
import { PayLines } from "./PayLines";

export interface SalaryTarget {
  employeeId: string;
  name: string;
  wage: number;
  tds: number | null;
}

/** Mounted only while open. */
export function SalaryStructureEditor({ target, onClose, onSaved }: { target: SalaryTarget; onClose: () => void; onSaved: () => void }) {
  const [wage, setWage] = useState(String(target.wage || ""));
  const [tds, setTds] = useState(String(target.tds ?? ""));
  const [from, setFrom] = useState(thisMonth());
  const [pay, setPay] = useState<PayBreakdown | null>(null);
  const [busy, setBusy] = useState(false);
  const amount = Number(wage) || 0;
  const tax = tds.trim() === "" ? null : Number(tds) || 0; // empty: Rostra works it out

  // The API works out the preview, so it always agrees with the payslip.
  useEffect(() => {
    if (amount <= 0) return;
    let stale = false;
    const id = setTimeout(() => {
      RostraApi.previewSalary(target.employeeId, amount, tax)
        .then((p) => !stale && setPay(p))
        .catch(() => !stale && setPay(null));
    }, 300);
    return () => {
      stale = true;
      clearTimeout(id);
    };
  }, [target.employeeId, amount, tax]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await RostraApi.updateSalary(target.employeeId, amount, tax, from);
      toast.success(`Salary saved for ${target.name}`);
      onSaved();
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not update the salary");
    } finally {
      setBusy(false);
    }
  };

  const label = "block text-sm font-semibold text-slate-800 mb-1.5";
  return (
    <Dialog title="Salary" description={`${target.name} (${target.employeeId})`} onClose={onClose} className="max-w-3xl">
      <form onSubmit={save} className="flex flex-col gap-4">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div>
            <label htmlFor="wage" className={label}>Monthly gross wage (₹)</label>
            <input id="wage" type="number" required min={1} max={100000000} step="any" value={wage} onChange={(e) => setWage(e.target.value)} className={`${inputClass} font-mono font-bold`} />
          </div>
          <div>
            <label htmlFor="tds" className={label}>Income tax a month (₹)</label>
            <input id="tds" type="number" min={0} max={100000000} step="any" placeholder="Automatic" value={tds} onChange={(e) => setTds(e.target.value)} aria-describedby="tds-hint" className={`${inputClass} font-mono`} />
          </div>
          <div>
            <label htmlFor="from" className={label}>Starts from</label>
            <input id="from" type="month" required max={thisMonth()} value={from} onChange={(e) => setFrom(e.target.value)} className={inputClass} />
          </div>
        </div>
        <p id="tds-hint" className="text-sm text-slate-600">Leave income tax empty and Rostra works it out for the new tax regime. Enter your own amount if this person chose the old regime or earned money elsewhere since April.</p>
        {pay && amount > 0 && (
          <div className="flex flex-col gap-4" aria-live="polite">
            <p className="p-4 rounded-2xl bg-cyan-50 border border-cyan-200 text-sm text-cyan-950">
              Take-home for a full month: <strong className="font-mono text-lg">{formatCurrency(pay.netSalary)}</strong>
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-start">
              <PayLines title="Earnings" lines={pay.earnings} />
              <div className="flex flex-col gap-4">
                <PayLines title="Deductions" lines={pay.deductions} minus />
                {pay.employer.length > 0 && <PayLines title="Paid by the company on top" lines={pay.employer} />}
              </div>
            </div>
          </div>
        )}
        <div className="flex gap-3 pt-1">
          <button type="button" onClick={onClose} className="px-5 py-3 rounded-2xl bg-slate-100 hover:bg-slate-200 text-sm font-bold focus-visible:outline-2 focus-visible:outline-cyan-600">Cancel</button>
          <button type="submit" disabled={busy || amount <= 0} className="flex-1 inline-flex items-center justify-center gap-2 px-5 py-3 rounded-2xl bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white text-sm font-bold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600">
            <Save className="w-4 h-4" aria-hidden="true" /> {busy ? "Saving…" : "Save salary"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
