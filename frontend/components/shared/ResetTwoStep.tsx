"use client";

import React from "react";
import { toast } from "sonner";
import { RostraApi } from "@/lib/api";

export function ResetTwoStep({ who, of }: { who: string; of: Parameters<typeof RostraApi.resetTwoStep>[0] }) {
  const reset = async () => {
    if (!window.confirm(`Turn off two-step sign-in for ${who}? Only do this after making sure it is really them asking. They can turn it on again.`)) return;
    try {
      await RostraApi.resetTwoStep(of);
      toast.success(`${who} can now sign in with only their password`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not turn it off");
    }
  };
  return (
    <p className="mt-4 text-sm text-slate-600">
      Did {who} lose their phone?{" "}
      <button type="button" onClick={reset} className="font-semibold text-cyan-800 underline focus-visible:outline-2 focus-visible:outline-cyan-600">Turn off two-step sign-in</button>
    </p>
  );
}
