import { jsPDF } from "jspdf";
import type { PayLine, Payslip } from "./types";
import { formatCurrency, formatDate, periodLabel } from "./utils";

// The PDF's built-in font has no rupee sign.
// shortcut: it also has no Indian scripts; embed a Noto font when a customer needs names in them.
const plain = (s: string) => s.replace(/₹\s?/g, "Rs ").replace(/[’‘]/g, "'");
const LEFT = 14;
const RIGHT = 196;

export function generatePayslipPDF(slip: Payslip): void {
  const doc = new jsPDF({ unit: "mm", format: "a4" });
  const period = periodLabel(slip.month, slip.year);
  const a = slip.attendanceSummary;
  let y = 20;

  const put = (text: string, x: number, at: number, size = 9, style: "normal" | "bold" = "normal", grey = false, align: "left" | "right" = "left") => {
    doc.setFont("helvetica", style).setFontSize(size).setTextColor(grey ? 90 : 20);
    doc.text(plain(text), x, at, { align });
  };
  const rule = () => {
    doc.setDrawColor(205).line(LEFT, y, RIGHT, y);
    y += 6;
  };

  put(slip.companyName, LEFT, y, 16, "bold");
  put(`Payslip, ${period}`, RIGHT, y, 12, "bold", false, "right");
  y += 6;
  if (slip.companyAddress) {
    const address: string[] = doc.setFontSize(9).splitTextToSize(plain(slip.companyAddress.replace(/\s+/g, " ")), 110);
    address.forEach((l, i) => put(l, LEFT, y + i * 4.5, 9, "normal", true));
    y += address.length * 4.5;
  }
  y += 3;
  if (slip.status === "ESTIMATE") {
    put("ESTIMATE. This month is not closed yet, so the figures can still change.", LEFT, y, 10, "bold");
    y += 5;
  }
  rule();

  const facts: [string, string][] = [
    ["Name", slip.employeeName],
    ["Employee ID", slip.employeeId],
    ["Job title", slip.designation],
    ["Department", slip.department],
    ["Joined", formatDate(slip.joiningDate)],
    ["Paid days", `${a.paidDays} of ${a.daysInMonth}`],
    ["Paid leave", `${a.paidLeaveDays}`],
    ["Unpaid days", `${a.lossOfPayDays}`],
  ];
  facts.forEach(([k, v], i) => {
    const x = i % 2 ? 108 : LEFT;
    put(k, x, y, 9, "normal", true);
    put(v, x + 26, y, 9, "bold");
    if (i % 2) y += 6;
  });
  y += 1;
  rule();

  const block = (title: string, lines: PayLine[], total?: [string, number]) => {
    if (!lines.length) return;
    put(title, LEFT, y, 11, "bold");
    y += 6;
    for (const l of lines) {
      put(l.label, LEFT, y, 9);
      put(formatCurrency(l.amount), RIGHT, y, 9, "bold", false, "right");
      const why: string[] = doc.setFontSize(8).splitTextToSize(plain(l.why), 100);
      why.forEach((w, i) => put(w, 64, y + i * 4, 8, "normal", true));
      y += Math.max(1, why.length) * 4 + 1.8;
    }
    if (total) {
      put(total[0], LEFT, y + 0.5, 9, "bold");
      put(formatCurrency(total[1]), RIGHT, y + 0.5, 9, "bold", false, "right");
      y += 4;
    }
    y += 2;
    rule();
  };
  block("Earnings", slip.earnings, ["Gross pay", slip.grossSalary]);
  block("Deductions", slip.deductions, ["Total deductions", slip.totalDeductions]);

  y += 2;
  put("Net pay", LEFT, y, 14, "bold");
  put(formatCurrency(slip.netSalary), RIGHT, y, 14, "bold", false, "right");
  y += 7;
  rule();
  block("Paid by the company on top of your salary", slip.employer);

  put("Made by computer, so it needs no signature.", LEFT, 285, 8, "normal", true);
  doc.save(`Payslip_${slip.employeeId}_${slip.year}-${String(slip.month).padStart(2, "0")}.pdf`);
}
