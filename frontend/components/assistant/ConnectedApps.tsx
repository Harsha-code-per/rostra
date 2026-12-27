"use client";

import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { RostraApi } from "@/lib/api";
import type { MyConnections } from "@/lib/types";
import { formatDate } from "@/lib/utils";

const link = "font-semibold text-cyan-800 underline focus-visible:outline-2 focus-visible:outline-cyan-600";

function Copyable({ label, text }: { label: string; text: string }) {
  const copy = () => navigator.clipboard.writeText(text).then(() => toast.success("Copied"), () => toast.error("Copy failed. Select the text and copy it."));
  return (
    <div>
      <p className="font-semibold text-slate-900">{label}</p>
      <div className="mt-1 flex items-center gap-3 rounded-xl border border-slate-300 bg-slate-50 px-3 py-2">
        <code className="min-w-0 flex-1 select-all break-all text-slate-900">{text}</code>
        <button type="button" onClick={copy} aria-label={`Copy: ${label}`} className={link}>Copy</button>
      </div>
    </div>
  );
}

/** The person's own AI assistants and coding agents: how to connect one, and which ones have access. */
export function ConnectedApps() {
  const [data, setData] = useState<MyConnections | null>(null);
  useEffect(() => {
    RostraApi.getConnections().then(setData).catch(() => undefined); // the card stays hidden; the page shows its own error
  }, []);
  if (!data || (!data.allowed && !data.connections.length)) return null;

  const remove = async (id: string, app: string) => {
    if (!window.confirm(`Disconnect ${app}? It loses access at once.`)) return;
    try {
      await RostraApi.disconnect(id);
      setData({ ...data, connections: data.connections.filter((c) => c.id !== id) });
      toast.success(`${app} is disconnected`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not disconnect it");
    }
  };

  return (
    <section aria-labelledby="apps" className="rounded-3xl border border-slate-200 bg-white p-6 text-sm shadow-sm">
      <h2 id="apps" className="font-bold">Connected assistants</h2>
      <p className="text-slate-600">Ask about your pay and leave from Claude or a coding agent you already use.</p>
      {data.connections.length > 0 && (
        <ul className="mt-3 divide-y divide-slate-100">
          {data.connections.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <span>
                <strong className="block">{c.app}</strong>
                <span className="text-slate-600">{c.mayChange ? "Can read and make changes" : "Can only read"}. Connected {formatDate(c.connectedAt)}{c.lastUsedAt ? `, last used ${formatDate(c.lastUsedAt)}` : ", not used yet"}.</span>
              </span>
              <button type="button" onClick={() => remove(c.id, c.app)} aria-label={`Disconnect ${c.app}`} className={link}>Disconnect</button>
            </li>
          ))}
        </ul>
      )}
      {data.allowed && (
        <details className="mt-4">
          <summary className="cursor-pointer font-semibold text-cyan-800 focus-visible:outline-2 focus-visible:outline-cyan-600">How to connect one</summary>
          <div className="mt-3 flex flex-col gap-4">
            <Copyable label="In Claude and other assistants: add a custom connector with this address" text={data.address} />
            <Copyable label="In Claude Code: run this, then type /mcp to sign in" text={`claude mcp add --transport http rostra ${data.address}`} />
            <p className="text-slate-600">Your assistant opens Rostra so you can sign in and allow it. It never sees your password.</p>
          </div>
        </details>
      )}
    </section>
  );
}
