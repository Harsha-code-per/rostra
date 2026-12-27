import { CLOCK } from "./shots";
import { clamp, lerp, smooth } from "./camera";

/** Moves the words, the navigation bar, the cinema bars and the clock along with the scroll. */
export function createCopy(root: HTMLElement, still: boolean) {
  const all = (selector: string, from: ParentNode = root) => Array.from(from.querySelectorAll<HTMLElement>(selector));
  const beats = all("[data-beat]").map((element) => ({
    element,
    words: all("[data-word]", element),
    rest: Array.from(element.children).filter((child): child is HTMLElement => child instanceof HTMLElement && !/^H\d$/.test(child.tagName)),
    shown: true,
  }));
  const nav = root.querySelector<HTMLElement>("[data-nav]")!;
  const bars = all("[data-bar]");
  const clock = root.querySelector<HTMLElement>("[data-clock]")!;
  let time = "";

  function place(k: number, d: number) {
    const beat = beats[k];
    // The first headline's entrance is a CSS animation, so it plays before any script has loaded.
    const enter = still ? 1 - smooth(0.3, 0.5, -d) : k === 0 ? 1 : clamp((d + 0.25) / 0.2);
    const leave = still ? smooth(0.3, 0.5, d) : smooth(0.05, 0.21, d);
    const shown = enter > 0 && leave < 1;
    if (!shown && !beat.shown) return;
    beat.shown = shown;
    // Transparent rather than hidden: screen readers and the Tab key must still reach every beat.
    beat.element.style.opacity = String(shown ? 1 - leave : 0);
    beat.element.toggleAttribute("data-on", shown && enter > 0.5 && leave < 0.5);
    if (!shown || still) return;
    beat.element.style.setProperty("--dim", String(smooth(0, 0.6, enter)));
    const pullsBack = (k === 4 && d > 0) || k === 5;
    beat.element.style.transform = `scale(${pullsBack ? (d > 0 ? 1 - leave * 0.3 : 1 + (1 - enter) * 0.12) : 1 + leave * leave * 0.55 - (1 - enter) * 0.05})`;
    beat.words.forEach((word, j) => {
      const start = (j / beat.words.length) * 0.5;
      word.style.transform = `translateY(${(1 - smooth(start, start + 0.5, enter)) * 112}%)`;
    });
    beat.rest.forEach((item, j) => {
      const o = smooth(0.45 + j * 0.12, 0.8 + j * 0.08, enter);
      item.style.opacity = String(o);
      item.style.translate = `0 ${(1 - o) * 26}px`;
    });
  }

  return {
    count: beats.length,
    beatOf: (target: EventTarget | null) => beats.findIndex((b) => target instanceof Node && b.element.contains(target)),
    update(T: number) {
      const i = clamp(Math.floor(T), 0, beats.length - 2);
      const f = T - i;
      beats.forEach((_, k) => place(k, T - k));
      nav.toggleAttribute("data-scrolled", T > 0.06);
      nav.toggleAttribute("data-day", T > 2.62 && T < 3.2);
      const closed = still ? 0 : smooth(0.1, 0.3, f) * (1 - smooth(0.74, 0.92, f));
      for (const bar of bars) bar.style.transform = `scaleY(${closed})`;
      const minutes = Math.floor(lerp(CLOCK[i], CLOCK[i + 1], f));
      const h = Math.floor(minutes / 60);
      const next = `${h % 12 || 12}:${String(minutes % 60).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`;
      if (next !== time) clock.textContent = time = next;
    },
  };
}
