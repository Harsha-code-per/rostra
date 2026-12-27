"use client";

import React, { useEffect, useRef, useState } from "react";
import { Send, Sparkles } from "lucide-react";
import { Dialog } from "@/components/shared/Dialog";
import { inputClass } from "@/components/shared/AuthShell";
import { ASSISTANT_CHANGED, RostraApi } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { PreparedChange } from "@/lib/types";

type State = "waiting" | "saving" | "done" | "dropped";
interface Message {
  role: "user" | "assistant";
  text: string;
  used?: string[];
  changes?: (PreparedChange & { state: State; error?: string })[];
}

const IDEAS = {
  staff: ["What changed in this month's payroll?", "What should I fix before I close the month?", "Who is on leave today?"],
  employee: ["Explain my latest payslip", "How many leave days do I have left?", "Who has opened my record?"],
};
const OUTCOME: Record<State, string> = { waiting: "not confirmed yet", saving: "not confirmed yet", done: "confirmed and done", dropped: "declined" };
const button = "rounded-xl px-4 py-2 text-sm font-bold disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600";

/** What the AI is told of the conversation, including what became of the changes it prepared. */
const history = (messages: Message[]) =>
  messages.slice(-39).map((m) => ({
    role: m.role,
    content: [m.text, ...(m.changes ?? []).map((c) => `[${c.text}: ${OUTCOME[c.state]}]`)].join("\n").slice(0, 20_000),
  }));

/** The button and chat window. Shows nothing until the company has connected an AI provider. */
export function Assistant() {
  const { user } = useAuth();
  const [provider, setProvider] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const log = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // Without an answer the button simply stays hidden: the app works the same without AI.
    const load = () => RostraApi.getAssistant().then((a) => setProvider(a.available ? a.provider : null)).catch(() => {});
    load();
    window.addEventListener(ASSISTANT_CHANGED, load);
    return () => window.removeEventListener(ASSISTANT_CHANGED, load);
  }, []);

  useEffect(() => {
    log.current?.scrollTo({ top: log.current.scrollHeight });
  }, [messages, busy, open]);

  if (!provider) return null;

  const ask = async (question: string) => {
    if (!question.trim() || busy) return;
    const next: Message[] = [...messages, { role: "user", text: question.trim() }];
    setMessages(next);
    setDraft("");
    setError(null);
    setBusy(true);
    try {
      const reply = await RostraApi.askAssistant(history(next));
      setMessages([...next, { role: "assistant", text: reply.text, used: reply.used, changes: reply.changes.map((c) => ({ ...c, state: "waiting" })) }]);
    } catch (e) {
      setMessages(messages);
      setDraft(question);
      setError(e instanceof Error ? e.message : "The assistant did not answer");
    } finally {
      setBusy(false);
    }
  };

  const setChange = (at: number, index: number, update: { state: State; error?: string }) =>
    setMessages((all) => all.map((m, i) => (i === at ? { ...m, changes: m.changes?.map((c, j) => (j === index ? { ...c, ...update } : c)) } : m)));

  const confirm = async (at: number, index: number, change: PreparedChange) => {
    setChange(at, index, { state: "saving", error: undefined });
    try {
      await RostraApi.confirmChange(change);
      setChange(at, index, { state: "done" });
    } catch (e) {
      setChange(at, index, { state: "waiting", error: e instanceof Error ? e.message : "That did not work" });
    }
  };

  return (
    <>
      <button onClick={() => setOpen(true)} className="inline-flex h-10 items-center gap-2 rounded-full border border-stone-200 bg-white px-4 text-sm font-semibold text-stone-900 hover:bg-stone-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-700">
        <Sparkles className="h-4 w-4 text-teal-800" aria-hidden="true" /> Ask Rostra
      </button>
      {open && (
        <Dialog title="Ask Rostra" description={`It sees only what you can see here. Questions and the data needed to answer them go to ${provider}, through your company's own account.`} onClose={() => setOpen(false)} className="max-w-2xl">
          <div ref={log} role="log" aria-label="Conversation" aria-busy={busy} tabIndex={0} className="flex max-h-[50dvh] min-h-40 flex-col gap-4 overflow-y-auto rounded-xl focus-visible:outline-2 focus-visible:outline-cyan-600">
            {messages.length === 0 && (
              <ul className="flex flex-col items-start gap-2">
                {IDEAS[user?.role === "EMPLOYEE" ? "employee" : "staff"].map((idea) => (
                  <li key={idea}><button onClick={() => ask(idea)} disabled={busy} className="rounded-2xl border border-slate-300 px-4 py-2.5 text-left text-sm font-medium text-slate-900 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-cyan-600">{idea}</button></li>
                ))}
              </ul>
            )}
            {messages.map((m, at) => (
              <div key={at} className={m.role === "user" ? "max-w-[85%] self-end rounded-2xl bg-slate-900 px-4 py-2.5 text-white" : "max-w-full text-slate-900"}>
                <span className="sr-only">{m.role === "user" ? "You: " : "Rostra: "}</span>
                <p className="whitespace-pre-line break-words text-sm leading-relaxed">{m.role === "user" ? m.text : m.text.replaceAll("**", "")}</p>
                {!!m.used?.length && <p className="mt-1.5 text-sm text-slate-600">Looked at: {m.used.join(", ")}</p>}
                {m.changes?.map((c, i) => (
                  <div key={i} className="mt-3 rounded-2xl border border-slate-300 p-4">
                    <p className="break-words text-sm font-semibold">{c.text}</p>
                    {c.error && <p role="alert" className="mt-2 text-sm text-red-800">{c.error}</p>}
                    {c.state === "done" && <p role="status" className="mt-2 text-sm font-semibold text-emerald-800">Done</p>}
                    {c.state === "dropped" && <p role="status" className="mt-2 text-sm text-slate-600">Not done</p>}
                    {(c.state === "waiting" || c.state === "saving") && (
                      <div className="mt-3 flex gap-2">
                        <button onClick={() => confirm(at, i, c)} disabled={c.state === "saving"} className={`${button} bg-slate-900 text-white hover:bg-slate-800`}>{c.state === "saving" ? "Working…" : "Confirm"}</button>
                        <button onClick={() => setChange(at, i, { state: "dropped" })} disabled={c.state === "saving"} className={`${button} border border-slate-300 text-slate-900 hover:bg-slate-50`}>Do not do this</button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            ))}
            {busy && <p className="text-sm text-slate-600">Looking it up…</p>}
          </div>
          {error && <p role="alert" className="mt-3 rounded-2xl border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</p>}
          <form onSubmit={(e) => { e.preventDefault(); ask(draft); }} className="mt-4 flex gap-2">
            <label htmlFor="ask" className="sr-only">Your question</label>
            <input id="ask" autoFocus autoComplete="off" maxLength={2000} placeholder="Ask about pay, leave or attendance" value={draft} onChange={(e) => setDraft(e.target.value)} className={inputClass} />
            <button type="submit" disabled={busy || !draft.trim()} aria-label="Send" className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-slate-900 text-white hover:bg-slate-800 disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-600"><Send className="h-4 w-4" aria-hidden="true" /></button>
          </form>
          <p className="mt-3 text-sm text-slate-600">
            AI can be wrong. Check a figure on the payslip before you act on it.
            {messages.length > 0 && !busy && <> <button type="button" onClick={() => { setMessages([]); setError(null); }} className="font-semibold text-cyan-800 underline focus-visible:outline-2 focus-visible:outline-cyan-600">Start over</button></>}
          </p>
        </Dialog>
      )}
    </>
  );
}
