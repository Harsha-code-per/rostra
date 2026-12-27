import { ActivityList } from "@/components/activity/ActivityList";

export default function ActivityPage() {
  return (
    <div className="flex flex-col gap-6">
      <div className="p-6 rounded-3xl bg-white border border-slate-200 shadow-sm">
        <h1 className="text-xl sm:text-2xl font-bold font-heading text-slate-900">Change log</h1>
        <p className="text-sm text-slate-600 max-w-2xl">Who changed what, and who opened private details. Nobody can edit or delete an entry here, and each person sees the entries about themselves on their profile.</p>
      </div>
      <div className="p-6 rounded-3xl bg-white border border-slate-200"><ActivityList scope="company" /></div>
    </div>
  );
}
