"use client";

import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { inputClass } from "@/components/shared/AuthShell";
import { ASSISTANT_CHANGED, RostraApi } from "@/lib/api";
import type { AiSettings as Settings, AppAccess } from "@/lib/types";

const labelClass = "block text-sm font-semibold text-slate-800 mb-1.5";
const button = "inline-flex items-center justify-center px-5 py-2.5 rounded-xl font-bold text-sm disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600";
const secondary = `${button} border border-slate-300 bg-white text-slate-900 hover:bg-slate-50`;

function Form({ initial, onChange }: { initial: Settings; onChange: (s: Settings) => void }) {
  const { connection, providers } = initial;
  const [provider, setProvider] = useState(connection?.provider ?? "");
  const [baseUrl, setBaseUrl] = useState(connection?.baseUrl ?? "");
  const [key, setKey] = useState("");
  const [model, setModel] = useState(connection?.model ?? "");
  const [audience, setAudience] = useState(connection?.audience ?? "EVERYONE");
  const [models, setModels] = useState<string[]>([]);
  const [busy, setBusy] = useState<"models" | "save" | "remove" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const custom = provider === "CUSTOM";
  // The saved key stays with the address it was entered for.
  const saved = !!connection && connection.provider === provider && (!custom || connection.baseUrl === baseUrl.trim().replace(/\/+$/, ""));
  const address = { provider, baseUrl: custom ? baseUrl : null, key: key || null };
  const ready = !!provider && (!!key || saved) && (!custom || !!baseUrl);

  const run = async (what: "models" | "save" | "remove", work: () => Promise<void>) => {
    setBusy(what);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work");
    } finally {
      setBusy(null);
    }
  };
  const loadModels = () =>
    run("models", async () => {
      const found = await RostraApi.listAiModels(address);
      setModels(found);
      if (!found.length) setError("This provider lists no models. Type the model's name instead.");
    });
  const save = (e: React.FormEvent) => {
    e.preventDefault();
    run("save", async () => {
      onChange({ providers, connection: await RostraApi.connectAi({ ...address, model, audience }) });
      setKey("");
      window.dispatchEvent(new Event(ASSISTANT_CHANGED));
      toast.success("The assistant answered and is ready");
    });
  };
  const remove = () => {
    if (!window.confirm("Turn off the AI assistant for everyone and delete the saved key?")) return;
    run("remove", async () => {
      await RostraApi.disconnectAi();
      onChange({ providers, connection: null });
      setProvider("");
      setModel("");
      window.dispatchEvent(new Event(ASSISTANT_CHANGED));
      toast.success("The assistant is off and the key is deleted");
    });
  };

  return (
    <form onSubmit={save}>
      <fieldset disabled={!!busy} className="grid min-w-0 grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="ai-provider" className={labelClass}>AI provider</label>
          <select id="ai-provider" required value={provider} onChange={(e) => { setProvider(e.target.value); setModels([]); setModel(""); setKey(""); }} className={inputClass}>
            <option value="">Choose a provider</option>
            {providers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="ai-key" className={labelClass}>API key</label>
          <input id="ai-key" type="password" autoComplete="off" required={!saved} minLength={8} maxLength={500} value={key} onChange={(e) => setKey(e.target.value)} placeholder={saved ? `Saved, ends in ${connection.keyHint}` : ""} aria-describedby="ai-key-hint" className={inputClass} />
          <p id="ai-key-hint" className="mt-1 text-sm text-slate-600">Stored encrypted. Nobody can read it here again, not even you.</p>
        </div>
        {custom && (
          <div className="sm:col-span-2">
            <label htmlFor="ai-url" className={labelClass}>Address</label>
            <input id="ai-url" type="url" required pattern="https://.*" maxLength={300} placeholder="https://api.example.com/v1" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} aria-describedby="ai-url-hint" className={inputClass} />
            <p id="ai-url-hint" className="mt-1 text-sm text-slate-600">Works with any provider that offers an “OpenAI-compatible” address. Their documentation calls it the base URL.</p>
          </div>
        )}
        <div className="sm:col-span-2">
          <label htmlFor="ai-model" className={labelClass}>Model</label>
          <div className="flex flex-wrap gap-2">
            <input id="ai-model" required maxLength={200} list="ai-models" autoComplete="off" value={model} onChange={(e) => setModel(e.target.value)} aria-describedby="ai-model-hint" className={`${inputClass} min-w-0 flex-1 basis-56`} />
            <datalist id="ai-models">{models.map((m) => <option key={m} value={m} />)}</datalist>
            <button type="button" onClick={loadModels} disabled={!ready} className={secondary}>{busy === "models" ? "Loading…" : "Load the list"}</button>
          </div>
          <p id="ai-model-hint" role="status" className="mt-1 text-sm text-slate-600">{models.length ? `${models.length} models found. Type in the box to choose one.` : "It has to support tools, also called function calling."}</p>
        </div>
        <fieldset className="sm:col-span-2">
          <legend className={labelClass}>Who can use it</legend>
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            {([["EVERYONE", "Everyone"], ["STAFF", "Only HR and admins"]] as const).map(([v, text]) => (
              <label key={v} className="flex items-center gap-2 text-sm text-slate-900"><input type="radio" name="ai-audience" checked={audience === v} onChange={() => setAudience(v)} className="h-5 w-5 accent-slate-900" /> {text}</label>
            ))}
          </div>
        </fieldset>
        <div className="rounded-2xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950 sm:col-span-2">
          <strong className="block">Before you connect</strong>
          Pay and leave data needed for an answer is sent to this provider under your agreement with them. Some free plans let the provider train on what you send. Read their data terms first, and use a paid plan for real staff data if you are unsure.
        </div>
        {error && <p role="alert" className="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-800 sm:col-span-2">{error}</p>}
        <div className="flex flex-wrap gap-3 sm:col-span-2">
          <button type="submit" className={`${button} bg-slate-900 text-white hover:bg-slate-800`}>{busy === "save" ? "Testing…" : connection ? "Test and save" : "Test and connect"}</button>
          {connection && <button type="button" onClick={remove} className={secondary}>{busy === "remove" ? "Turning off…" : "Turn off and delete key"}</button>}
        </div>
      </fieldset>
    </form>
  );
}

export function AiSettings() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    RostraApi.getAiSettings().then(setSettings).catch((e) => setError(e instanceof Error ? e.message : "Could not load the AI settings"));
  }, []);
  return (
    <section aria-labelledby="ai" className="rounded-3xl border border-slate-200 bg-white p-6">
      <h2 id="ai" className="font-bold text-slate-900">AI assistant</h2>
      <p className="mb-4 text-sm text-slate-600">Optional. Connect your own account with an AI provider, and people can ask questions about their pay, leave and attendance. Without a key, everything else works the same.</p>
      {error && <p role="alert" className="text-sm text-red-800">{error}</p>}
      {settings && <Form initial={settings} onChange={setSettings} />}
    </section>
  );
}

const ACCESS: [AppAccess, string][] = [["OFF", "Nobody"], ["STAFF", "Only HR and admins"], ["EVERYONE", "Everyone"]];

/** Whether people may connect an assistant of their own, such as Claude or a coding agent. */
export function AppAccessSettings() {
  const [access, setAccess] = useState<AppAccess | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    RostraApi.getAppAccess().then(setAccess).catch((e) => setError(e instanceof Error ? e.message : "Could not load this setting"));
  }, []);
  const change = async (next: AppAccess) => {
    const before = access;
    setAccess(next);
    try {
      await RostraApi.setAppAccess(next);
      toast.success("Saved");
    } catch (e) {
      setAccess(before);
      toast.error(e instanceof Error ? e.message : "Could not save it");
    }
  };
  return (
    <section aria-labelledby="app-access" className="rounded-3xl border border-slate-200 bg-white p-6">
      <h2 id="app-access" className="font-bold text-slate-900">Connected assistants</h2>
      <p className="mb-4 text-sm text-slate-600">Let people use Rostra from an AI assistant of their own, such as Claude or a coding agent. It sees only what that person may see, and what it reads goes to the company behind it. Choosing “Nobody” cuts off every connected assistant at once.</p>
      {error && <p role="alert" className="text-sm text-red-800">{error}</p>}
      {access && (
        <fieldset>
          <legend className={labelClass}>Who may connect one</legend>
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            {ACCESS.map(([v, text]) => (
              <label key={v} className="flex items-center gap-2 text-sm text-slate-900"><input type="radio" name="app-access" checked={access === v} onChange={() => change(v)} className="h-5 w-5 accent-slate-900" /> {text}</label>
            ))}
          </div>
        </fieldset>
      )}
    </section>
  );
}
