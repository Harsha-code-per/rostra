"use client";

import React, { useEffect, useState } from "react";
import { RostraApi } from "@/lib/api";
import type { Payslip } from "@/lib/types";
import { thisMonth } from "@/lib/utils";
import { DownloadPayslip, PayslipView } from "@/components/payroll/PayslipView";
import { inputClass } from "@/components/shared/AuthShell";

export default function EmployeePayrollPage() {
  const [period, setPeriod] = useState(thisMonth());
  const [slip, setSlip] = useState<Payslip | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stale = false;
    RostraApi.getMyPayslip(period)
      .then((d) => !stale && (setSlip(d), setError(null)))
      .catch((e) => !stale && (setSlip(null), setError(e instanceof Error ? e.message : "Could not load your payslip")));
    return () => {
      stale = true;
    };
  }, [period]);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4 p-6 rounded-3xl bg-white border border-slate-200 shadow-sm">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold font-heading text-slate-900">Your pay</h1>
          <p className="text-sm text-slate-600">Every line says how it was worked out.</p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label htmlFor="period" className="block text-sm font-semibold text-slate-800 mb-1.5">Month</label>
            <input id="period" type="month" max={thisMonth()} value={period} onChange={(e) => e.target.value && setPeriod(e.target.value)} className={inputClass} />
          </div>
          {slip && <DownloadPayslip slip={slip} />}
        </div>
      </div>
      {error && <p role="alert" className="p-4 rounded-2xl bg-red-50 border border-red-200 text-sm text-red-800">{error}</p>}
      {!slip && !error && <p role="status" className="text-sm text-slate-600">Loading your payslip…</p>}
      {slip && <div className="p-6 rounded-3xl bg-white border border-slate-200 shadow-sm"><PayslipView slip={slip} /></div>}
    </div>
  );
}
