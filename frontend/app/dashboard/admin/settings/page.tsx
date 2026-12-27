"use client";

import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Download, Plus, Trash2 } from "lucide-react";
import { RostraApi } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { CompanySettings, CompanySettingsView, Holiday } from "@/lib/types";
import { formatDate } from "@/lib/utils";
import { AiSettings, AppAccessSettings } from "@/components/assistant/AiSettings";
import { inputClass } from "@/components/shared/AuthShell";

const card = "p-6 rounded-3xl bg-white border border-slate-200";
const labelClass = "block text-sm font-semibold text-slate-800 mb-1.5";
const primary = "inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white font-bold text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600";
const WEEKS: [CompanySettings["workWeek"], string][] = [
  ["MON_FRI", "Monday to Friday"],
  ["MON_SAT", "Monday to Saturday"],
  ["ALT_SAT", "Monday to Saturday, 2nd and 4th Saturday off"],
];
const LEAVE: [keyof CompanySettings["leaveDays"], string][] = [["PAID", "Paid leave"], ["SICK", "Sick leave"], ["CASUAL", "Casual leave"]];

function Holidays({ initial, canEdit }: { initial: Holiday[]; canEdit: boolean }) {
  const [list, setList] = useState(initial);
  const [day, setDay] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save the holiday");
    } finally {
      setBusy(false);
    }
  };
  const add = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => {
      const added = await RostraApi.addHoliday(day, name.trim());
      setList((l) => [...l, added].sort((a, b) => a.day.localeCompare(b.day)));
      setDay("");
      setName("");
    });
  };
  const remove = (h: Holiday) =>
    run(async () => {
      await RostraApi.removeHoliday(h.day);
      setList((l) => l.filter((x) => x.id !== h.id));
    });

  return (
    <section aria-labelledby="holidays" className={card}>
      <h2 id="holidays" className="font-bold text-slate-900">Holidays</h2>
      <p className="text-sm text-slate-600 mb-4">Paid for everyone, and never taken from leave.</p>
      {list.length === 0 && <p className="text-sm text-slate-600 mb-4">No holidays yet. Until you add them, a public holiday counts as a working day.</p>}
      <ul className="divide-y divide-slate-100 text-sm mb-4">
        {list.map((h) => (
          <li key={h.id} className="py-2.5 flex items-center justify-between gap-4">
            <span><strong>{h.name}</strong> <span className="text-slate-600">{formatDate(h.day)}</span></span>
            {canEdit && (
              <button onClick={() => remove(h)} disabled={busy} aria-label={`Remove ${h.name}`} className="grid h-9 w-9 place-items-center rounded-xl text-slate-600 hover:bg-rose-50 hover:text-rose-800 focus-visible:outline-2 focus-visible:outline-cyan-600"><Trash2 className="w-4 h-4" aria-hidden="true" /></button>
            )}
          </li>
        ))}
      </ul>
      {canEdit && (
        <form onSubmit={add} className="flex flex-wrap items-end gap-3">
          <div><label htmlFor="hol-day" className={labelClass}>Date</label><input id="hol-day" type="date" required value={day} onChange={(e) => setDay(e.target.value)} className={inputClass} /></div>
          <div className="flex-1 min-w-40"><label htmlFor="hol-name" className={labelClass}>Name</label><input id="hol-name" required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} className={inputClass} /></div>
          <button type="submit" disabled={busy} className={primary}><Plus className="w-4 h-4" aria-hidden="true" /> Add holiday</button>
        </form>
      )}
    </section>
  );
}

function SettingsForm({ initial, canEdit }: { initial: CompanySettingsView; canEdit: boolean }) {
  const { states } = initial;
  const [s, setS] = useState<CompanySettings>(() => {
    const { name, registeredAddress, state, workWeek, pfEnabled, pfCapped, esiEnabled, requireTwoStep, leaveDays, carryForward } = initial;
    return { name, registeredAddress, state, workWeek, pfEnabled, pfCapped, esiEnabled, requireTwoStep, leaveDays, carryForward };
  });
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof CompanySettings>(key: K, value: CompanySettings[K]) => setS((p) => ({ ...p, [key]: value }));
  const tax = states.find((x) => x.code === s.state)?.professionalTax;

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await RostraApi.updateCompanySettings(s);
      toast.success("Settings saved");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not save the settings");
    } finally {
      setBusy(false);
    }
  };

  const check = (key: "pfEnabled" | "pfCapped" | "esiEnabled" | "requireTwoStep", text: string, hint: string, disabled = false) => (
    <label className="flex gap-3 text-sm">
      <input type="checkbox" checked={s[key]} disabled={disabled} onChange={(e) => set(key, e.target.checked)} className="mt-0.5 h-5 w-5 shrink-0 accent-slate-900" />
      <span><strong className="block text-slate-900">{text}</strong><span className="text-slate-600">{hint}</span></span>
    </label>
  );

  return (
    <form onSubmit={save}>
      <fieldset disabled={!canEdit || busy} className="flex flex-col gap-6 min-w-0">
        <section aria-labelledby="company" className={card}>
          <h2 id="company" className="font-bold text-slate-900 mb-4">Company</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div><label htmlFor="co-name" className={labelClass}>Name on payslips</label><input id="co-name" required minLength={2} maxLength={255} value={s.name} onChange={(e) => set("name", e.target.value)} className={inputClass} /></div>
            <div>
              <label htmlFor="co-state" className={labelClass}>State</label>
              <select id="co-state" value={s.state ?? ""} onChange={(e) => set("state", e.target.value || null)} aria-describedby="state-hint" className={inputClass}>
                <option value="">Choose a state</option>
                {states.map((x) => <option key={x.code} value={x.code}>{x.name}</option>)}
              </select>
              <p id="state-hint" className="mt-1 text-sm text-slate-600">
                {!s.state && "Needed before you can close a month."}
                {tax === "calculated" && "Rostra works out professional tax for this state."}
                {tax === "none" && "This state has no professional tax."}
                {tax === "unsupported" && "Rostra does not work out professional tax for this state yet and deducts nothing. Ask your accountant."}
              </p>
            </div>
            <div className="sm:col-span-2"><label htmlFor="co-address" className={labelClass}>Registered address, printed on payslips</label><textarea id="co-address" rows={2} maxLength={1000} value={s.registeredAddress ?? ""} onChange={(e) => set("registeredAddress", e.target.value || null)} className={inputClass} /></div>
          </div>
        </section>

        <section aria-labelledby="week" className={card}>
          <h2 id="week" className="font-bold text-slate-900 mb-4">Working week and leave</h2>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="sm:col-span-3">
              <label htmlFor="co-week" className={labelClass}>Working days</label>
              <select id="co-week" value={s.workWeek} onChange={(e) => set("workWeek", e.target.value as CompanySettings["workWeek"])} className={inputClass}>
                {WEEKS.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
              </select>
            </div>
            {LEAVE.map(([key, text]) => (
              <div key={key}>
                <label htmlFor={`leave-${key}`} className={labelClass}>{text}, days a year</label>
                <input id={`leave-${key}`} type="number" required min={0} max={366} value={s.leaveDays[key]} onChange={(e) => set("leaveDays", { ...s.leaveDays, [key]: Number(e.target.value) })} className={inputClass} />
              </div>
            ))}
            {LEAVE.map(([key, text]) => (
              <div key={key}>
                <label htmlFor={`carry-${key}`} className={labelClass}>{text}, days carried over</label>
                <input id={`carry-${key}`} type="number" required min={0} max={366} value={s.carryForward[key]} onChange={(e) => set("carryForward", { ...s.carryForward, [key]: Number(e.target.value) })} aria-describedby="carry-hint" className={inputClass} />
              </div>
            ))}
            <p id="carry-hint" className="sm:col-span-3 text-sm text-slate-600">The most unused days that move into the next year. With 0, unused days end on 31 December.</p>
          </div>
        </section>

        <section aria-labelledby="funds" className={card}>
          <h2 id="funds" className="font-bold text-slate-900 mb-1">Provident fund and ESI</h2>
          <p className="text-sm text-slate-600 mb-4">Ask your accountant if you are not sure which ones your company is registered for.</p>
          <div className="flex flex-col gap-4">
            {check("pfEnabled", "We deduct provident fund", "Normally required from 20 people. You can leave out one person on their profile.")}
            {check("pfCapped", "Stop at the legal ceiling", "12% of at most ₹25,000 a month. Untick to contribute on full pay.", !s.pfEnabled)}
            {check("esiEnabled", "We are registered for ESI", "Deducted for people whose pay without HRA is ₹21,000 a month or less.")}
          </div>
        </section>

        <section aria-labelledby="signin" className={card}>
          <h2 id="signin" className="font-bold text-slate-900 mb-4">Sign-in</h2>
          {check("requireTwoStep", "Everyone needs two-step sign-in", "A password and a code from their phone. People without it, you included, set it up the next time they use Rostra.")}
        </section>
        {canEdit && <div><button type="submit" className={primary}>{busy ? "Saving…" : "Save settings"}</button></div>}
      </fieldset>
    </form>
  );
}

function ExportData() {
  const [busy, setBusy] = useState(false);
  const download = async () => {
    setBusy(true);
    try {
      const url = URL.createObjectURL(await RostraApi.exportCompany());
      Object.assign(document.createElement("a"), { href: url, download: "rostra-company-data.zip" }).click();
      URL.revokeObjectURL(url);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not prepare the download");
    } finally {
      setBusy(false);
    }
  };
  return (
    <section aria-labelledby="export" className={card}>
      <h2 id="export" className="font-bold text-slate-900">Your data</h2>
      <p className="text-sm text-slate-600 mb-4">Everything Rostra holds for your company, as spreadsheets: people, attendance, leave, pay, payslips and the change log. It contains everyone&rsquo;s private details, so keep it safe. The change log shows who downloaded it.</p>
      <button onClick={download} disabled={busy} className={primary}><Download className="w-4 h-4" aria-hidden="true" /> {busy ? "Preparing…" : "Download all data"}</button>
    </section>
  );
}

export default function SettingsPage() {
  const { user } = useAuth();
  const [view, setView] = useState<CompanySettingsView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const canEdit = user?.role === "ADMIN";

  useEffect(() => {
    RostraApi.getCompanySettings().then(setView).catch((e) => setError(e instanceof Error ? e.message : "Could not load the settings"));
  }, []);

  return (
    <div className="flex flex-col gap-6">
      <div className="p-6 rounded-3xl bg-white border border-slate-200 shadow-sm">
        <h1 className="text-xl sm:text-2xl font-bold font-heading text-slate-900">Settings</h1>
        <p className="text-sm text-slate-600">{canEdit ? "These decide how pay and leave are worked out. Months you have closed do not change." : "Only an admin can change these."}</p>
      </div>
      {error && <p role="alert" className="p-4 rounded-2xl bg-red-50 border border-red-200 text-sm text-red-800">{error}</p>}
      {!view && !error && <p role="status" className="text-sm text-slate-600">Loading…</p>}
      {view && <SettingsForm initial={view} canEdit={canEdit} />}
      {view && <Holidays initial={view.holidays} canEdit={canEdit} />}
      {canEdit && <AiSettings />}
      {canEdit && <AppAccessSettings />}
      {canEdit && <ExportData />}
    </div>
  );
}
