import Lenis from "lenis";
import { clamp, frameAt, lerp, middle, onScreen, smooth, type Frame } from "./camera";
import { createCopy } from "./copy";
import { chooseQuality, Clip, lighter, stillUrl, type Quality } from "./footage";
import { createPacer } from "./pacer";
import { createRenderer } from "./renderer";
import { SHOTS, officeWindow } from "./shots";

export const UPRIGHT = "(max-aspect-ratio: 4/5)";
export const REDUCED = "(prefers-reduced-motion: reduce)";
/** Too short for full-screen scenes (a large zoom level, for example): the page becomes a plain document. */
export const FLAT = "(max-height: 359px)";

const FULL: [number, number] = [0, 1];
const MAX_PIXELS = 2560 * 1440;

/** Runs the landing page film inside `root` and returns a function that stops it. */
export function startFilm(root: HTMLElement): () => void {
  if (matchMedia(FLAT).matches) return () => {};
  const find = <T extends HTMLElement>(name: string) => root.querySelector<T>(`[data-${name}]`)!;
  const [canvas, track, poster, tag] = [find<HTMLCanvasElement>("film"), find("track"), find("poster"), find("tag")];
  const still = matchMedia(REDUCED).matches;
  const upright = matchMedia(UPRIGHT).matches;
  const stop = new AbortController();
  const on = { signal: stop.signal, passive: true };

  const copy = createCopy(root, still);
  const last = copy.count - 1;
  const renderer = createRenderer(canvas, SHOTS.length);
  const clips = SHOTS.map((_, k) => new Clip(k, (picture) => renderer?.upload(k, picture)));
  const crops = SHOTS.map((s) => (upright ? s.tall : FULL));
  // Scenes at rest stay as sharp as the chip allows. Flights are blurred anyway, so they may be coarser.
  const freshPacers = () => ({ rest: createPacer(), flight: createPacer(0.8) });
  let pacers = freshPacers(), pacer = pacers.rest, movedAt = -Infinity, retryAt = Infinity;
  const lenis = still ? null : new Lenis({ lerp: 0.075 });

  let width = 0, height = 0, span = 1;
  const measure = () => {
    [width, height] = [canvas.clientWidth, canvas.clientHeight];
    span = (track.offsetHeight - innerHeight) / last;
    const density = Math.min(devicePixelRatio, 2, Math.sqrt(MAX_PIXELS / (width * height)));
    renderer?.resize(Math.round(width * density * pacer.scale), Math.round(height * density * pacer.scale));
  };
  measure();
  addEventListener("resize", measure, on);

  const goTo = (beat: number, immediate = false) => {
    const y = beat * span;
    if (lenis) lenis.scrollTo(y, immediate ? { immediate } : { duration: 1.6 + (Math.abs(y - scrollY) / span) * 1.3 });
    else scrollTo(0, y);
  };
  root.addEventListener("click", (event) => {
    const link = event.target instanceof Element && event.target.closest<HTMLElement>("a[data-to]");
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    goTo(Number(link.dataset.to));
  }, { signal: stop.signal });
  // Tabbing to a control in another beat brings that beat on screen.
  root.addEventListener("focusin", (event) => {
    const beat = copy.beatOf(event.target);
    if (beat >= 0 && Math.abs(beat - scrollY / span) > 0.3) goTo(beat, true);
  }, on);

  let quality: Quality | null = null;
  let photographs = false;
  if (renderer) {
    void loadPictures();
    addEventListener("pointerdown", () => clips.forEach((c) => c.unblock()), on);
  }
  async function loadPictures() {
    const now = clamp(Math.round(scrollY / span), 0, last);
    await clips[now].loadStill(stillUrl(now, upright));
    if (stop.signal.aborted) return;
    photographs = true;
    if (!still) quality = await chooseQuality(upright);
  }

  const pointer = { x: 0, y: 0, easedX: 0, easedY: 0 };
  addEventListener("pointermove", (event) => {
    pointer.x = event.clientX / innerWidth - 0.5;
    pointer.y = event.clientY / innerHeight - 0.5;
  }, on);

  let T = scrollY / span, before = performance.now(), sinking = 0, raf = 0, photograph = 0;
  const speed = { shot: -1, a: 0, b: 0, blurA: 0, blurB: 0 };

  /** Motion blur comes from real camera speed, so a paused scroll is always sharp. */
  function blurOf(shot: number, frame: Frame, dt: number): [number, number] {
    const [a, b] = [Math.log(frame.viewA[2]), Math.log(frame.viewB[2])];
    const same = speed.shot === shot && !still;
    const ease = (blur: number, was: number, is: number) => (same ? lerp(blur, clamp(((was - is) / dt) * 0.055, -0.22, 0.22), 0.35) : 0);
    speed.blurA = ease(speed.blurA, speed.a, a);
    speed.blurB = ease(speed.blurB, speed.b, b);
    Object.assign(speed, { shot, a, b });
    const seen = (blur: number) => (Math.abs(blur) < 0.003 ? 0 : Math.abs(blur));
    return [seen(speed.blurA), seen(speed.blurB)];
  }

  function updateClips(i: number, f: number, dt: number) {
    clips.forEach((clip, k) => {
      if (Math.abs(k - T) < 1.5) void clip.loadStill(stillUrl(k, upright));
      const visible = (k === i && f < 0.9) || (k === i + 1 && f > 0.06);
      const soon = (k === i && f < 0.9) || (k === i + 1 && f > 0.02);
      if (soon && quality) clip.open(quality);
      else if (Math.abs(k - T) > 2) clip.close();
      // Scrolling flies the drone down through the sunrise; left alone, it keeps sinking slowly.
      if (k === 0 && i === 0 && clip.video) {
        sinking = Math.min(sinking + dt * 0.6, 2.6);
        clip.scrubTo(clamp(sinking + smooth(0, 1, T / 0.62) * 16, 0, 20.8));
      }
      clip.update(visible);
    });
  }

  /** Slow frames: the clips still to come are lighter, and once they play, the picture may be sharp again. */
  function lightenFootage(i: number) {
    const next = lighter(quality);
    if (!next) return;
    quality = next;
    retryAt = i + 2;
  }

  /** The name tag is pinned to the empty window. */
  function pinTag(i: number, f: number, frame: Frame) {
    const opacity = i === 2 ? 1 - smooth(0.05, 0.14, f) : i === 1 ? smooth(0.93, 0.99, f) : 0;
    tag.style.opacity = String(opacity);
    if (!opacity) return;
    const pane = officeWindow(clips[2].time);
    const [x, y] = onScreen(i === 2 ? frame.viewA : frame.viewB, [middle(pane)[0], pane[2][1]]);
    tag.style.transform = `translate(${Math.min(width - 14, x * width + 70)}px,${y * height + 12}px) translateX(-100%)`;
  }

  /** Without a graphics chip: the photograph of the nearest beat. */
  function showPhotograph() {
    const k = Math.round(T);
    if (k === photograph) return;
    photograph = k;
    poster.style.backgroundImage = `url(${stillUrl(k, upright)})`;
  }

  function tick(now: number) {
    raf = requestAnimationFrame(tick);
    const dt = clamp((now - before) / 1000, 0.004, 0.05);
    const length = now - before;
    before = now;
    lenis?.raf(now);
    T += (clamp(scrollY / span, 0, last) - T) * (still ? 1 : 1 - Math.exp(-dt * 6));
    pointer.easedX += (pointer.x - pointer.easedX) * dt * 2.2;
    pointer.easedY += (pointer.y - pointer.easedY) * dt * 2.2;
    copy.update(T);
    if (!renderer) return showPhotograph();
    if (!photographs) return;

    const i = clamp(Math.floor(T), 0, last - 1);
    const f = T - i;
    updateClips(i, f, dt);
    const sway: [number, number] = still ? [0, 0] : [pointer.easedX * 0.014 + Math.sin(now / 2300) * 0.0016, pointer.easedY * 0.014 + Math.sin(now / 1700 + 1) * 0.0016];
    const wanted = now - movedAt < 250 ? pacers.flight : pacers.rest;
    if (wanted !== pacer) {
      pacer = wanted;
      measure();
    } else if (pacer.frame(length)) {
      measure();
      lightenFootage(i);
    }
    if (i >= retryAt) {
      retryAt = Infinity;
      pacers = freshPacers();
    }
    const frame = frameAt(i, f, { aspect: width / height, times: clips.map((c) => c.time), sway, still });
    const blur = blurOf(i, frame, dt);
    if (blur[0] + blur[1] > 0.004) movedAt = now;
    renderer.draw(i, frame, { blur, time: still ? 0 : (now / 1000) % 10, crops });
    pinTag(i, f, frame);
    canvas.dataset.ready = "";
  }
  raf = requestAnimationFrame(tick);

  return () => {
    stop.abort();
    cancelAnimationFrame(raf);
    lenis?.destroy();
    clips.forEach((c) => c.close());
    renderer?.dispose();
    delete canvas.dataset.ready;
  };
}
