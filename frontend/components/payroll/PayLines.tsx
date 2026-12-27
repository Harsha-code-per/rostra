import type { PayLine } from "@/lib/types";
import { formatCurrency } from "@/lib/utils";

/** Pay lines, each with the reason for its amount. */
export function PayLines({ title, lines, total, minus }: { title: string; lines: PayLine[]; total?: [string, number]; minus?: boolean }) {
  const sign = minus ? "−" : "";
  return (
    <section className="p-4 rounded-2xl border border-slate-200 text-sm">
      <h3 className="font-bold text-slate-900 mb-2 pb-2 border-b border-slate-100">{title}</h3>
      {lines.length === 0 && <p className="text-slate-600">Nothing.</p>}
      <dl className="flex flex-col gap-3">
        {lines.map((l) => (
          <div key={l.key} className="grid grid-cols-[1fr_auto] gap-x-4">
            <dt className="font-semibold text-slate-800">{l.label}</dt>
            <dd className="font-mono font-bold text-slate-900 text-right">{sign}{formatCurrency(l.amount)}</dd>
            <dd className="text-xs text-slate-600">{l.why}</dd>
          </div>
        ))}
        {total && (
          <div className="flex justify-between gap-4 pt-3 border-t border-slate-100 font-bold">
            <dt>{total[0]}</dt>
            <dd className="font-mono">{sign}{formatCurrency(total[1])}</dd>
          </div>
        )}
      </dl>
    </section>
  );
}
