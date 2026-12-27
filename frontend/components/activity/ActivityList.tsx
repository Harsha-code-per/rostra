"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ACTIVITY_PAGE, RostraApi, type ActivityScope } from "@/lib/api";
import type { ActivityEvent } from "@/lib/types";

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });

/** The change log: everything in the company, only what concerns the signed-in person, or what Rostra staff did to workspaces. */
export function ActivityList({ scope }: { scope: ActivityScope }) {
  const [events, setEvents] = useState<ActivityEvent[] | null>(null);
  const [more, setMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    (offset: number) =>
      RostraApi.getActivity(scope, offset)
        .then((page) => {
          setEvents((old) => (offset ? [...(old ?? []), ...page] : page));
          setMore(page.length === ACTIVITY_PAGE);
          setError(null);
        })
        .catch((e) => setError(e instanceof Error ? e.message : "Could not load the change log")),
    [scope]
  );
  useEffect(() => {
    load(0);
  }, [load]);

  if (error) return <p role="alert" className="p-4 rounded-2xl bg-red-50 border border-red-200 text-sm text-red-800">{error}</p>;
  if (!events) return <p role="status" className="text-sm text-slate-600">Loading…</p>;
  if (!events.length) return <p className="text-sm text-slate-600">{scope === "me" ? "Nobody else has opened or changed your record yet." : "Nothing has been changed yet."}</p>;
  return (
    <>
      <ul className="divide-y divide-slate-100 text-sm">
        {events.map((e) => (
          <li key={e.id} className="py-3 flex flex-wrap justify-between gap-x-6 gap-y-1">
            <span className="text-slate-800 min-w-0">
              <strong className="text-slate-900">{e.actor}</strong> {e.summary}
              {scope !== "me" && e.about && <span className="text-slate-600"> ({e.about})</span>}
            </span>
            <time dateTime={e.at} className="text-slate-600 whitespace-nowrap">{when(e.at)}</time>
          </li>
        ))}
      </ul>
      {more && (
        <button onClick={() => load(events.length)} className="mt-4 px-4 py-2.5 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-sm font-bold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600">Show older entries</button>
      )}
    </>
  );
}
