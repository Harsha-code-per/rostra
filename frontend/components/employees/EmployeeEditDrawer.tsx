"use client";

import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Save } from "lucide-react";
import type { CompanySettingsView, Employee } from "@/lib/types";
import { todayInIndia } from "@/lib/utils";
import { RostraApi } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { Dialog } from "@/components/shared/Dialog";
import { LeaveBalances } from "@/components/employees/LeaveBalances";
import { PayDetails } from "@/components/employees/PayDetails";
import { ResetTwoStep } from "@/components/shared/ResetTwoStep";
import { inputClass } from "@/components/shared/AuthShell";

interface Props {
  employee: Employee | null;
  isOpen: boolean;
  onClose: () => void;
  onSaved: (updated: Employee) => void;
}

const Field = ({ id, label, children }: { id: string; label: string; children: React.ReactNode }) => (
  <div>
    <label htmlFor={id} className="block text-sm font-semibold text-slate-800 mb-1.5">{label}</label>
    {children}
  </div>
);

function EditForm({ employee, onClose, onSaved }: { employee: Employee; onClose: () => void; onSaved: (e: Employee) => void }) {
  const { user, updateCurrentUserEmployee } = useAuth();
  const isStaff = user?.role === "ADMIN" || user?.role === "HR";
  const [f, setF] = useState({
    phone: employee.phone,
    address: employee.address,
    department: employee.department,
    designation: employee.designation,
    joiningDate: employee.joiningDate,
    ended: employee.status === "TERMINATED",
    lastWorkingDay: employee.lastWorkingDay ?? todayInIndia(),
    pfMember: employee.pfMember,
    ptExempt: employee.ptExempt,
    workState: employee.workState ?? "",
    ecName: employee.emergencyContact?.name ?? "",
    ecRel: employee.emergencyContact?.relationship ?? "",
    ecPhone: employee.emergencyContact?.phone ?? "",
  });
  const [states, setStates] = useState<CompanySettingsView["states"]>([]);
  useEffect(() => {
    if (isStaff) RostraApi.getCompanySettings().then((s) => setStates(s.states)).catch(() => undefined); // the saved state still shows
  }, [isStaff]);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF((p) => ({ ...p, [k]: e.target.type === "checkbox" ? (e.target as HTMLInputElement).checked : e.target.value }));

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const updates: Partial<Employee> = {
        phone: f.phone,
        address: f.address,
        emergencyContact: { name: f.ecName, relationship: f.ecRel, phone: f.ecPhone },
        ...(isStaff
          ? {
              department: f.department,
              designation: f.designation,
              joiningDate: f.joiningDate,
              pfMember: f.pfMember,
              ptExempt: f.ptExempt,
              workState: f.workState || null,
              status: f.ended ? "TERMINATED" : "ACTIVE",
              ...(f.ended ? { lastWorkingDay: f.lastWorkingDay } : {}),
            }
          : {}),
      };
      const saved = await RostraApi.updateEmployee(employee.employeeId, updates);
      if (user?.employee.employeeId === employee.employeeId) updateCurrentUserEmployee(saved);
      toast.success("Profile updated");
      onSaved(saved);
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not save changes");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      {isStaff && (
        <fieldset className="grid grid-cols-1 sm:grid-cols-3 gap-3 p-4 rounded-2xl bg-cyan-50/70 border border-cyan-200">
          <legend className="px-1 text-xs font-bold uppercase tracking-wider text-cyan-900">HR controls</legend>
          <Field id="ed-dept" label="Department"><input id="ed-dept" value={f.department} onChange={set("department")} required maxLength={100} className={inputClass} /></Field>
          <Field id="ed-desig" label="Designation"><input id="ed-desig" value={f.designation} onChange={set("designation")} required maxLength={100} className={inputClass} /></Field>
          <Field id="ed-joined" label="Joined"><input id="ed-joined" type="date" value={f.joiningDate} onChange={set("joiningDate")} required className={inputClass} /></Field>
          <div className="sm:col-span-3">
            <Field id="ed-state" label="Works in">
              <select id="ed-state" value={f.workState} onChange={set("workState")} aria-describedby="ed-state-hint" className={inputClass}>
                <option value="">The company&rsquo;s state</option>
                {f.workState && !states.length && <option value={f.workState}>{f.workState}</option>}
                {states.map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
              </select>
            </Field>
            <p id="ed-state-hint" className="mt-1 text-sm text-slate-700">Decides their professional tax.</p>
          </div>
          <div className="sm:col-span-3 flex flex-col gap-2.5 text-sm font-semibold text-slate-800">
            <label className="flex items-center gap-2.5"><input type="checkbox" checked={f.pfMember} onChange={set("pfMember")} className="h-5 w-5 accent-slate-900" /> Provident fund member</label>
            <label className="flex items-center gap-2.5"><input type="checkbox" checked={f.ptExempt} onChange={set("ptExempt")} className="h-5 w-5 accent-slate-900" /> Exempt from professional tax</label>
            <label className="flex items-center gap-2.5"><input type="checkbox" checked={f.ended} onChange={set("ended")} className="h-5 w-5 accent-slate-900" /> No longer works here</label>
          </div>
          {f.ended && (
            <>
              <Field id="ed-last" label="Last working day"><input id="ed-last" type="date" min={f.joiningDate} max={todayInIndia()} value={f.lastWorkingDay} onChange={set("lastWorkingDay")} required className={inputClass} /></Field>
              <p role="status" className="sm:col-span-2 self-end text-sm text-slate-800">{employee.firstName} is paid up to this day. Once you save, they are signed out and cannot sign in. Their records stay, and you can undo this.</p>
            </>
          )}
        </fieldset>
      )}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field id="ed-phone" label="Phone"><input id="ed-phone" type="tel" autoComplete="tel" value={f.phone} onChange={set("phone")} maxLength={50} className={inputClass} /></Field>
        <Field id="ed-addr" label="Address"><input id="ed-addr" autoComplete="street-address" value={f.address} onChange={set("address")} className={inputClass} /></Field>
      </div>
      <fieldset className="grid grid-cols-1 sm:grid-cols-3 gap-3 p-4 rounded-2xl bg-slate-50 border border-slate-200">
        <legend className="px-1 text-xs font-bold uppercase tracking-wider text-slate-700">Emergency contact</legend>
        <Field id="ed-ecn" label="Name"><input id="ed-ecn" value={f.ecName} onChange={set("ecName")} className={inputClass} /></Field>
        <Field id="ed-ecr" label="Relationship"><input id="ed-ecr" value={f.ecRel} onChange={set("ecRel")} className={inputClass} /></Field>
        <Field id="ed-ecp" label="Phone"><input id="ed-ecp" type="tel" value={f.ecPhone} onChange={set("ecPhone")} className={inputClass} /></Field>
      </fieldset>
      <div className="flex gap-3 pt-1">
        <button type="button" onClick={onClose} className="px-5 py-3 rounded-2xl bg-slate-100 hover:bg-slate-200 text-slate-800 font-bold text-sm focus-visible:outline-2 focus-visible:outline-cyan-600">Cancel</button>
        <button type="submit" disabled={busy} className="flex-1 inline-flex items-center justify-center gap-2 px-5 py-3 rounded-2xl bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white font-bold text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600">
          <Save className="w-4 h-4" aria-hidden="true" /> {busy ? "Saving…" : "Save changes"}
        </button>
      </div>
      {isStaff && user?.employee.employeeId !== employee.employeeId && <ResetTwoStep who={employee.firstName} of={{ employeeId: employee.employeeId }} />}
    </form>
  );
}

export function EmployeeEditDrawer({ employee, isOpen, onClose, onSaved }: Props) {
  const { user } = useAuth();
  if (!isOpen || !employee) return null;
  return (
    <Dialog title="Edit profile" description={`${employee.firstName} ${employee.lastName} (${employee.employeeId})`} onClose={onClose} className="max-w-xl">
      <EditForm employee={employee} onClose={onClose} onSaved={onSaved} />
      {(user?.role === "ADMIN" || user?.role === "HR") && (
        <>
          <section aria-labelledby="pd-title" className="mt-6 pt-5 border-t border-slate-200">
            <h3 id="pd-title" className="font-bold text-sm text-slate-900 mb-3">Bank and tax details</h3>
            <PayDetails employeeId={employee.employeeId} canEdit />
          </section>
          <LeaveBalances employeeId={employee.employeeId} />
        </>
      )}
    </Dialog>
  );
}
