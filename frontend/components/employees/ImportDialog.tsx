"use client";

import React, { useState } from "react";
import { toast } from "sonner";
import { AlertTriangle, CheckCircle2, Download } from "lucide-react";
import { RostraApi } from "@/lib/api";
import type { ImportResult } from "@/lib/types";
import { downloadCsv } from "@/lib/utils";
import { Dialog } from "@/components/shared/Dialog";
import { inputClass } from "@/components/shared/AuthShell";

const HEADINGS = ["First name", "Last name", "Work email", "Employee ID", "Phone", "Department", "Job title", "Joining date", "Monthly wage", "Work state", "PAN", "UAN", "Bank account", "IFSC"];
const EXAMPLE = ["Priya", "Nair", "priya@yourcompany.com", "", "", "Sales", "Account manager", "2026-04-01", 45000, "", "", "", "", ""];
const MAX_BYTES = 1_000_000;
const quiet = "inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-slate-100 hover:bg-slate-200 font-semibold text-sm focus-visible:outline-2 focus-visible:outline-cyan-600";
const strong = "px-5 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white font-bold text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600";
const people = (n: number) => `${n} ${n === 1 ? "person" : "people"}`;

/** Pick a CSV, see every problem by line, then add everyone at once. Nothing is saved before the last step. */
export function ImportDialog({ onClose, onImported }: { onClose: () => void; onImported: () => void }) {
  const [csv, setCsv] = useState("");
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const send = async (text: string, save: boolean) => {
    setBusy(true);
    setError(null);
    try {
      const r = await RostraApi.importPeople(text, save);
      setCsv(text);
      setResult(r);
      if (r.saved) onImported();
    } catch (e) {
      setResult(null);
      setError(e instanceof Error ? e.message : "Could not read this file");
    } finally {
      setBusy(false);
    }
  };

  const pick = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = ""; // so the same file can be picked again after it was corrected
    if (!file) return;
    setResult(null);
    if (file.size > MAX_BYTES) return setError("This file is too large. Split it into smaller ones.");
    await send(await file.text(), false);
  };

  const close = () => {
    if (result?.saved && !result.emailed && !window.confirm("Did you download the sign-in links? They are not shown again.")) return;
    onClose();
  };

  if (result?.saved) {
    const links = () => {
      downloadCsv("rostra-sign-in-links.csv", [["Name", "Work email", "Employee ID", "Personal link, works once for 7 days"], ...result.people.map((p) => [p.name, p.email, p.employeeId, p.link ?? ""])]);
      toast.success("Links downloaded");
    };
    return (
      <Dialog title={`${people(result.people.length)} added`} onClose={close}>
        <p className="text-sm text-slate-800">
          {result.emailed
            ? "Each of them is being sent an email with a personal link to choose their password. You can also download the links, in case an email does not arrive."
            : "Email is not set up on this server, so nobody was told yet. Download the links and send each person their own."}{" "}
          A link works once, for 7 days. After that, “Forgot password” sends a new one.
        </p>
        <div className="mt-5 flex justify-end gap-2.5">
          <button onClick={links} className={quiet}><Download className="w-4 h-4" aria-hidden="true" /> Download links</button>
          <button onClick={close} className={strong}>Done</button>
        </div>
      </Dialog>
    );
  }

  const wrong = result?.people.filter((p) => p.problems.length) ?? [];
  return (
    <Dialog title="Import from a spreadsheet" description="Add many people at once. You see a check first, and nothing is saved until you confirm." onClose={onClose} className="max-w-2xl">
      <div className="flex flex-col gap-4 text-sm text-slate-800">
        <p>
          Save your sheet as CSV with one person per line.{" "}
          <button type="button" onClick={() => downloadCsv("rostra-people.csv", [HEADINGS, EXAMPLE])} className="font-semibold text-cyan-800 underline focus-visible:outline-2 focus-visible:outline-cyan-600">Download the template</button>
          . Dates are day first, like 01/04/2026. Employee ID, phone, wage, work state, bank and tax details can stay empty. Format the bank account column as text, or your spreadsheet shortens the number.
        </p>
        <div>
          <label htmlFor="im-file" className="block font-semibold mb-1.5">CSV file</label>
          <input id="im-file" type="file" accept=".csv,text/csv" onChange={pick} disabled={busy} className={inputClass} />
        </div>
        {busy && <p role="status">Working…</p>}
        {error && <p role="alert" className="p-4 rounded-2xl bg-red-50 border border-red-200 text-red-800">{error}</p>}
        {result && !busy && (
          <div role="status">
            {wrong.length ? (
              <p className="flex gap-2 font-semibold"><AlertTriangle className="w-4 h-4 mt-0.5 shrink-0 text-amber-700" aria-hidden="true" /> Correct {wrong.length === 1 ? "this line" : `these ${wrong.length} lines`} in your sheet, then choose the file again.</p>
            ) : (
              <p className="flex gap-2 font-semibold"><CheckCircle2 className="w-4 h-4 mt-0.5 shrink-0 text-emerald-700" aria-hidden="true" /> {people(result.people.length)} ready to add. Check that dates and wages were read correctly.</p>
            )}
          </div>
        )}
        {result && !busy && (
          <div className="max-h-72 overflow-auto rounded-2xl border border-slate-200" tabIndex={0} role="region" aria-label="People in the file">
            <table className="w-full text-left">
              <thead className="bg-slate-50 text-slate-700"><tr>
                <th scope="col" className="py-2.5 px-3 font-semibold">Line</th>
                <th scope="col" className="py-2.5 pr-3 font-semibold">Person</th>
                <th scope="col" className="py-2.5 pr-3 font-semibold">{wrong.length ? "Problem" : "Joined and wage"}</th>
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {(wrong.length ? wrong : result.people).map((p) => (
                  <tr key={p.line}>
                    <td className="py-2.5 px-3 font-mono align-top">{p.line}</td>
                    <td className="py-2.5 pr-3 align-top"><strong className="block">{p.name || "No name"}</strong><span className="text-slate-600 break-all">{p.email}</span></td>
                    <td className="py-2.5 pr-3 align-top">
                      {p.problems.length ? p.problems.map((x) => <span key={x} className="block">{x}</span>) : (
                        <>
                          <span className="block">{p.joiningDate && new Date(p.joiningDate).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })}</span>
                          <span className="text-slate-600">{p.wage ? `₹${p.wage.toLocaleString("en-IN")} a month` : "No wage yet"}, {p.employeeId}</span>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex justify-end gap-2.5">
          <button type="button" onClick={onClose} className={quiet}>Cancel</button>
          <button type="button" onClick={() => send(csv, true)} disabled={busy || !result || wrong.length > 0} className={strong}>{result && !wrong.length ? `Add ${people(result.people.length)}` : "Add people"}</button>
        </div>
      </div>
    </Dialog>
  );
}
