"use client";

import React from "react";
import { Download } from "lucide-react";
import { toast } from "sonner";
import type { Payslip } from "@/lib/types";
import { formatCurrency, formatDate, periodLabel } from "@/lib/utils";
import { Dialog } from "@/components/shared/Dialog";
import { PayLines } from "./PayLines";

const days = (n: number) => `${n} day${n === 1 ? "" : "s"}`;

/** How the paid days were counted, in one sentence. */
function dayCount({ attendanceSummary: a }: Payslip) {
  const parts = [`${days(a.presentDays)} worked`];
  if (a.paidLeaveDays) parts.push(`${days(a.paidLeaveDays)} of paid leave`);
  if (a.lossOfPayDays) parts.push(`${days(a.lossOfPayDays)} unpaid`);
  return `${a.paidDays} of ${a.daysInMonth} days paid: ${parts.join(", ")}. Weekly offs and holidays are paid.`;
}

export function DownloadPayslip({ slip }: { slip: Payslip }) {
  const download = async () => {
    try {
      // jsPDF is large; load it only when someone actually downloads a payslip.
      const { generatePayslipPDF } = await import("@/lib/pdf-generator");
      generatePayslipPDF(slip);
    } catch {
      toast.error("Could not generate the PDF");
    }
  };
  return (
    <button onClick={download} className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-bold text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600">
      <Download className="w-4 h-4" aria-hidden="true" /> Download PDF
    </button>
  );
}

export function PayslipView({ slip }: { slip: Payslip }) {
  return (
    <div className="flex flex-col gap-4">
      <div className="p-5 rounded-2xl bg-cyan-50 border border-cyan-200">
        <p className="text-sm font-bold text-cyan-950">Net pay for {periodLabel(slip.month, slip.year)}</p>
        <p className="my-1 text-3xl font-extrabold font-mono text-cyan-950">{formatCurrency(slip.netSalary)}</p>
        <p className="text-sm text-slate-800">{dayCount(slip)}</p>
        <p className="mt-2 text-sm text-slate-800">
          {slip.status === "FINAL" && slip.finalizedAt
            ? `Final. HR closed this month on ${formatDate(slip.finalizedAt)}.`
            : "Estimate. It follows attendance and leave until HR closes the month."}
        </p>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-start">
        <PayLines title="Earnings" lines={slip.earnings} total={["Gross pay", slip.grossSalary]} />
        <div className="flex flex-col gap-4">
          <PayLines title="Deductions" lines={slip.deductions} total={["Total deductions", slip.totalDeductions]} minus />
          {slip.employer.length > 0 && <PayLines title="Paid by the company on top" lines={slip.employer} />}
        </div>
      </div>
    </div>
  );
}

export function PayslipModal({ slip, onClose }: { slip: Payslip; onClose: () => void }) {
  return (
    <Dialog title={`Payslip for ${slip.employeeName}`} description={`${slip.employeeId}, ${slip.designation}, ${slip.department}`} onClose={onClose} className="max-w-3xl">
      <PayslipView slip={slip} />
      <div className="flex justify-end mt-4"><DownloadPayslip slip={slip} /></div>
    </Dialog>
  );
}
