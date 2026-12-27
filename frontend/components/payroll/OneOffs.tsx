"use client";

import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Plus, Trash2 } from "lucide-react";
import { RostraApi } from "@/lib/api";
import type { OneOff, Payslip } from "@/lib/types";
import { formatCurrency } from "@/lib/utils";
import { inputClass } from "@/components/shared/AuthShell";

const label = "block text-sm font-semibold text-slate-800 mb-1.5";

/** Bonuses and recoveries for one open month. Mount it with the month as key. */
export function OneOffs({ period, people, onChanged }: { period: string; people: Payslip[]; onChanged: () => void }) {
  const [list, setList] = useState<OneOff[]>([]);
  const [who, setWho] = useState("");
  const [kind, setKind] = useState<"add" | "take">("add");
  const [text, setText] = useState("");
  const [amount, setAmount] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    RostraApi.getOneOffs(period).then(setList).catch((e) => toast.error(e instanceof Error ? e.message : "Could not load the one-off amounts"));
  }, [period]);

  const run = async (work: () => Promise<OneOff[]>) => {
    setBusy(true);
    try {
      setList(await work());
      onChanged();
      return true;
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save");
      return false;
    } finally {
      setBusy(false);
    }
  };
  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    if (await run(() => RostraApi.addOneOff(period, who, text.trim(), Number(amount) * (kind === "add" ? 1 : -1)))) {
      setText("");
      setAmount("");
    }
  };
  const remove = (o: OneOff) =>
    run(async () => {
      await RostraApi.removeOneOff(o.id);
      return list.filter((x) => x.id !== o.id);
    });

  return (
    <section aria-labelledby="one-offs" className="p-6 rounded-3xl bg-white border border-slate-200">
      <h2 id="one-offs" className="font-bold text-slate-900">One-off payments and deductions</h2>
      <p className="text-sm text-slate-600 mb-4">For this month only, such as a bonus or an advance to pay back. A payment is taxed as salary. It does not count for provident fund or ESI.</p>
      {list.length > 0 && (
        <ul className="divide-y divide-slate-100 text-sm mb-4">
          {list.map((o) => (
            <li key={o.id} className="py-2.5 flex items-center justify-between gap-4">
              <span><strong>{o.employeeName}</strong> <span className="text-slate-600">{o.label}</span></span>
              <span className="flex items-center gap-2">
                <span className="font-mono font-bold">{o.amount < 0 ? "−" : "+"}{formatCurrency(Math.abs(o.amount))}</span>
                <button onClick={() => remove(o)} disabled={busy} aria-label={`Remove ${o.label} for ${o.employeeName}`} className="grid h-9 w-9 place-items-center rounded-xl text-slate-600 hover:bg-rose-50 hover:text-rose-800 focus-visible:outline-2 focus-visible:outline-cyan-600"><Trash2 className="w-4 h-4" aria-hidden="true" /></button>
              </span>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={add} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[1.4fr_1fr_1.4fr_1fr_auto] gap-3 items-end">
        <div>
          <label htmlFor="oo-who" className={label}>Person</label>
          <select id="oo-who" required value={who} onChange={(e) => setWho(e.target.value)} className={inputClass}>
            <option value="">Choose a person</option>
            {people.map((p) => <option key={p.employeeId} value={p.employeeId}>{p.employeeName} ({p.employeeId})</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="oo-kind" className={label}>Type</label>
          <select id="oo-kind" value={kind} onChange={(e) => setKind(e.target.value as "add" | "take")} className={inputClass}><option value="add">Payment</option><option value="take">Deduction</option></select>
        </div>
        <div>
          <label htmlFor="oo-text" className={label}>Name on the payslip</label>
          <input id="oo-text" required minLength={2} maxLength={100} value={text} onChange={(e) => setText(e.target.value)} className={inputClass} />
        </div>
        <div>
          <label htmlFor="oo-amount" className={label}>Amount (₹)</label>
          <input id="oo-amount" type="number" required min={0.01} max={100000000} step="any" value={amount} onChange={(e) => setAmount(e.target.value)} className={`${inputClass} font-mono`} />
        </div>
        <button type="submit" disabled={busy} className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white text-sm font-bold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600"><Plus className="w-4 h-4" aria-hidden="true" /> Add</button>
      </form>
    </section>
  );
}
