"use client";

import { useEffect, useRef, useState } from "react";

/** Drives the film behind the page. Everything inside it is server-rendered and readable without it. */
export function Film({ className, children }: { className: string; children: React.ReactNode }) {
  const root = useRef<HTMLDivElement>(null);
  const [run, setRun] = useState(0);

  useEffect(() => {
    const element = root.current!;
    const canvas = element.querySelector("canvas")!;
    let stopped = false;
    let stop = () => {};
    const listeners = new AbortController();
    const restart = () => setRun((n) => n + 1);

    void import("./film").then(({ startFilm, UPRIGHT, REDUCED, FLAT }) => {
      if (stopped) return;
      stop = startFilm(element);
      // A turned phone needs differently cropped footage; a changed motion setting needs another film.
      for (const query of [UPRIGHT, REDUCED, FLAT]) matchMedia(query).addEventListener("change", restart, { signal: listeners.signal });
      canvas.addEventListener("webglcontextlost", (event) => event.preventDefault(), { signal: listeners.signal });
      canvas.addEventListener("webglcontextrestored", restart, { signal: listeners.signal });
    });
    return () => {
      stopped = true;
      listeners.abort();
      stop();
    };
  }, [run]);

  return <div ref={root} className={className}>{children}</div>;
}
