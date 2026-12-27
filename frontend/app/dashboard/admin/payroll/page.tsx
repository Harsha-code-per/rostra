"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { AlertTriangle, CheckCircle2, Download, Edit3, FileText, Landmark, Lock, LockOpen } from "lucide-react";
import { RostraApi } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { PayrollRegister, Payslip } from "@/lib/types";
import { downloadCsv, formatCurrency, formatDate, periodLabel, thisMonth } from "@/lib/utils";
import { SalaryStructureEditor, type SalaryTarget } from "@/components/payroll/SalaryStructureEditor";
import { OneOffs } from "@/components/payroll/OneOffs";
import { PayslipModal } from "@/components/payroll/PayslipView";
import { AvatarBadge } from "@/components/shared/AvatarBadge";
import { Dialog } from "@/components/shared/Dialog";
import { inputClass } from "@/components/shared/AuthShell";

const primary = "inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white text-sm font-bold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600";
const secondary = "inline-flex items-center gap-2 px-4 py-2.5 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 disabled:opacity-50 text-sm font-bold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600";

function registerRows(r: PayrollRegister) {
  const amount = (s: Payslip, side: "deductions" | "employer", key: string) => s[side].find((l) => l.key === key)?.amount ?? 0;
  const oneOffs = (s: Payslip, side: "earnings" | "deductions") => s[side].filter((l) => l.key.startsWith("one_off")).reduce((sum, l) => sum + l.amount, 0);
  return [
    ["Employee ID", "Name", "Department", "Monthly wage", "Days in month", "Paid days", "Unpaid days", "Gross", "Provident fund", "ESI", "Professional tax", "Income tax (TDS)", "One-off payments", "One-off deductions", "Total deductions", "Net pay", "Company PF", "Company PF charges", "Company ESI", "Status"],
    ...r.payslips.map((s) => [
      s.employeeId, s.employeeName, s.department, s.wage, s.attendanceSummary.daysInMonth, s.attendanceSummary.paidDays, s.attendanceSummary.lossOfPayDays, s.grossSalary,
      amount(s, "deductions", "pf"), amount(s, "deductions", "esi"), amount(s, "deductions", "professional_tax"), amount(s, "deductions", "tds"), oneOffs(s, "earnings"), oneOffs(s, "deductions"), s.totalDeductions, s.netSalary,
      amount(s, "employer", "pf"), amount(s, "employer", "pf_charges"), amount(s, "employer", "esi"), s.status === "FINAL" ? "Final" : "Estimate",
    ]),
  ];
}

export default function AdminPayrollPage() {
  const { user } = useAuth();
  const [period, setPeriod] = useState(thisMonth());
  const [register, setRegister] = useState<PayrollRegister | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<SalaryTarget | null>(null);
  const [slip, setSlip] = useState<Payslip | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [unpaid, setUnpaid] = useState<string[]>([]); // no bank account saved, so not in the bank file
  const [y, m] = period.split("-").map(Number);
  const label = periodLabel(m, y);

  const load = useCallback(() => {
    let stale = false;
    RostraApi.getPayrollRegister(period)
      .then((r) => !stale && (setRegister(r), setError(null)))
      .catch((e) => !stale && setError(e instanceof Error ? e.message : "Could not load payroll"));
    return () => {
      stale = true;
    };
  }, [period]);
  useEffect(() => load(), [load]);

  const closed = register?.status === "FINAL";
  const checks = register?.checks ?? [];
  const blocked = checks.some((c) => c.blocking);
  const sum = (key: "grossSalary" | "netSalary" | "totalDeductions") => register?.payslips.reduce((s, p) => s + p[key], 0) ?? 0;

  const openSalary = async (s: Payslip) => {
    try {
      const e = (await RostraApi.getEmployees({ search: s.employeeId })).find((x) => x.employeeId === s.employeeId);
      setEditing({ employeeId: s.employeeId, name: s.employeeName, wage: e?.wage ?? s.wage, tds: e?.tds ?? null });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not open the salary");
    }
  };

  const bankFile = async () => {
    try {
      const { payments, missing } = await RostraApi.getBankFile(y, m);
      if (payments.length) downloadCsv(`bank-payments-${period}.csv`, [["Name", "Account number", "IFSC", "Amount", "Reference"], ...payments.map((p) => [p.name, p.bankAccount, p.bankIfsc, p.amount, `Salary ${label} ${p.employeeId}`])]);
      setUnpaid(missing);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not prepare the bank payments");
    }
  };

  const changeState = async () => {
    setBusy(true);
    try {
      setRegister(closed ? await RostraApi.reopenPayroll(y, m) : await RostraApi.closePayroll(y, m));
      toast.success(closed ? `${label} is open again` : `${label} is closed. Everyone can see their payslip.`);
      setUnpaid([]);
      setConfirming(false);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not change the month");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4 p-6 rounded-3xl bg-white border border-slate-200 shadow-sm">
        <div className="max-w-xl">
          <h1 className="text-xl sm:text-2xl font-bold font-heading text-slate-900">Payroll</h1>
          <p className="text-sm text-slate-600">Worked out from attendance and approved leave. Rostra does not move money; for a closed month you can download the payments for your bank.</p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label htmlFor="pay-month" className="block text-sm font-semibold text-slate-800 mb-1.5">Month</label>
            <input id="pay-month" type="month" max={thisMonth()} value={period} onChange={(e) => { if (e.target.value) { setRegister(null); setUnpaid([]); setPeriod(e.target.value); } }} className={inputClass} />
          </div>
          <button onClick={() => register && downloadCsv(`payroll-${period}.csv`, registerRows(register))} disabled={!register?.payslips.length} className={secondary}>
            <Download className="w-4 h-4" aria-hidden="true" /> Export CSV
          </button>
          {closed && <button onClick={bankFile} className={secondary}><Landmark className="w-4 h-4" aria-hidden="true" /> Bank payments</button>}
          {register && (!closed || user?.role === "ADMIN") && (
            <button onClick={() => setConfirming(true)} disabled={!closed && (blocked || !register.payslips.length)} className={closed ? secondary : primary}>
              {closed ? <LockOpen className="w-4 h-4" aria-hidden="true" /> : <Lock className="w-4 h-4" aria-hidden="true" />} {closed ? "Reopen month" : "Close month"}
            </button>
          )}
        </div>
      </div>

      {error && <p role="alert" className="p-4 rounded-2xl bg-red-50 border border-red-200 text-sm text-red-800">{error}</p>}

      {closed && register && (
        <p className="p-4 rounded-2xl bg-emerald-50 border border-emerald-200 text-sm text-emerald-950 flex items-center gap-2">
          <Lock className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{register.finalizedBy} closed {label}{register.finalizedAt ? ` on ${formatDate(register.finalizedAt)}` : ""}. Later changes to attendance, leave or salary cannot alter these payslips.</span>
        </p>
      )}

      {unpaid.length > 0 && (
        <p role="alert" className="p-4 rounded-2xl bg-amber-50 border border-amber-300 text-sm text-amber-950 flex gap-2">
          <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" aria-hidden="true" />
          <span><strong>Not in the bank payments:</strong> {unpaid.join(", ")}. {unpaid.length === 1 ? "This person has" : "These people have"} no bank account saved. Add it under Employees, then download again.</span>
        </p>
      )}

      {register && !closed && register.payslips.length > 0 && (
        <section aria-labelledby="checks" className="p-6 rounded-3xl bg-white border border-slate-200">
          <h2 id="checks" className="font-bold text-slate-900 mb-3">{checks.length ? `Look at ${checks.length === 1 ? "this" : `these ${checks.length}`} before you close ${label}` : `Ready to close ${label}`}</h2>
          {checks.length === 0 ? (
            <p className="text-sm text-slate-700 flex items-center gap-2"><CheckCircle2 className="w-4 h-4 text-emerald-700" aria-hidden="true" /> Rostra found nothing unusual.</p>
          ) : (
            <ul className="flex flex-col gap-2.5 text-sm text-slate-800 max-h-80 overflow-y-auto" tabIndex={0} aria-labelledby="checks">
              {checks.map((c, i) => (
                <li key={i} className="flex gap-2.5">
                  <AlertTriangle className={`w-4 h-4 mt-0.5 shrink-0 ${c.blocking ? "text-rose-700" : "text-amber-700"}`} aria-hidden="true" />
                  <span>
                    {c.employeeName ? <><strong>{c.employeeName}</strong> {c.text}.</> : c.text}
                    {c.blocking && !c.employeeName && <> <Link href="/dashboard/admin/settings" className="font-bold text-cyan-800 underline">Open Settings</Link></>}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {register && !closed && register.payslips.length > 0 && <OneOffs key={period} period={period} people={register.payslips} onChanged={load} />}

      <dl className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        {([["Gross pay", sum("grossSalary")], ["Deductions", sum("totalDeductions")], ["Net pay", sum("netSalary")]] as const).map(([k, v]) => (
          <div key={k} className="p-5 rounded-2xl bg-white border border-slate-200">
            <dt className="text-sm font-semibold text-slate-600">{k}</dt>
            <dd className="mt-1 text-2xl font-extrabold font-mono">{register ? formatCurrency(v) : "…"}</dd>
          </div>
        ))}
      </dl>

      <div className="rounded-3xl bg-white border border-slate-200 overflow-x-auto">
        {!register ? (
          !error && <p role="status" className="p-6 text-sm text-slate-600">Calculating payroll…</p>
        ) : register.payslips.length === 0 ? (
          <p className="p-8 text-center text-sm text-slate-600">Nobody worked here in {label}.</p>
        ) : (
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Payroll register for {label}</caption>
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-700">
              <tr>
                <th scope="col" className="py-3.5 px-4 font-semibold">Employee</th>
                <th scope="col" className="hidden sm:table-cell py-3.5 pr-4 font-semibold">Monthly wage</th>
                <th scope="col" className="py-3.5 pr-4 font-semibold">Paid days</th>
                <th scope="col" className="hidden sm:table-cell py-3.5 pr-4 font-semibold">Deductions</th>
                <th scope="col" className="py-3.5 pr-4 font-semibold">Net pay</th>
                <th scope="col" className="py-3.5 pr-4 text-right font-semibold"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {register.payslips.map((s) => (
                <tr key={s.employeeId}>
                  <td className="py-3.5 px-4">
                    <span className="flex items-center gap-3">
                      <AvatarBadge name={s.employeeName} department={s.department} size="sm" />
                      <span><span className="font-bold block">{s.employeeName}</span><span className="text-xs text-slate-600 font-mono">{s.employeeId}</span></span>
                    </span>
                  </td>
                  <td className="hidden sm:table-cell py-3.5 pr-4 font-mono">{s.wage ? formatCurrency(s.wage) : "Not set"}</td>
                  <td className="py-3.5 pr-4 font-mono whitespace-nowrap">{s.attendanceSummary.paidDays} / {s.attendanceSummary.daysInMonth}</td>
                  <td className="hidden sm:table-cell py-3.5 pr-4 font-mono">{formatCurrency(s.totalDeductions)}</td>
                  <td className="py-3.5 pr-4 font-mono font-bold text-cyan-900">{formatCurrency(s.netSalary)}</td>
                  <td className="py-3.5 pr-4 text-right">
                    <span className="inline-flex gap-1.5">
                      <button onClick={() => setSlip(s)} aria-label={`Payslip for ${s.employeeName}`} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-slate-200 font-semibold text-xs focus-visible:outline-2 focus-visible:outline-cyan-600"><FileText className="w-3.5 h-3.5" aria-hidden="true" /> Payslip</button>
                      <button onClick={() => openSalary(s)} aria-label={`Edit salary for ${s.employeeName}`} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-cyan-50 hover:bg-cyan-100 text-cyan-900 font-bold text-xs border border-cyan-300 focus-visible:outline-2 focus-visible:outline-cyan-600"><Edit3 className="w-3.5 h-3.5" aria-hidden="true" /> Salary</button>
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {editing && <SalaryStructureEditor target={editing} onClose={() => setEditing(null)} onSaved={load} />}
      {slip && <PayslipModal slip={slip} onClose={() => setSlip(null)} />}
      {confirming && register && (
        <Dialog title={closed ? `Reopen ${label}?` : `Close ${label}?`} onClose={() => setConfirming(false)}>
          <div className="flex flex-col gap-3 text-sm text-slate-800">
            {closed ? (
              <p>The {register.payslips.length} issued payslips become estimates again and will be worked out afresh when you close the month. Everyone can see in their change log that you reopened it.</p>
            ) : (
              <>
                <p>{register.payslips.length} payslips become final and each person is told. Attendance, leave and pay for {label} are then locked. An admin can reopen the month.</p>
                {period === thisMonth() && <p className="font-semibold">This month is not over. Days still to come are paid in full.</p>}
                {checks.length > 0 && <p className="font-semibold">You still have {checks.length} {checks.length === 1 ? "point" : "points"} to look at.</p>}
              </>
            )}
            <div className="flex justify-end gap-2.5 mt-2">
              <button onClick={() => setConfirming(false)} className={secondary}>Cancel</button>
              <button onClick={changeState} disabled={busy} className={primary}>{busy ? "Working…" : closed ? "Reopen month" : "Close month"}</button>
            </div>
          </div>
        </Dialog>
      )}
    </div>
  );
}
