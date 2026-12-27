import { CITY_LIGHT, FLAME, SHOTS, figure, officeWindow, sun, trainDoor, type Point, type Shot } from "./shots";

/** The part of a picture that fills the screen: its centre and its size. */
export type View = [x: number, y: number, w: number, h: number];

export const Mode = { fade: 0, opening: 1, sun: 2, silhouette: 3, flame: 4 } as const;

export interface Frame {
  viewA: View;
  viewB: View;
  mode: (typeof Mode)[keyof typeof Mode];
  mix: number;
  exposure: number;
  saturation: number;
  grow: number;
  hot: number;
  rim: number;
  dark: number;
  gainA: number;
  gainB: number;
  spot: Point;
  eye: Point;
  corners: Point[] | null;
}

export interface Conditions {
  /** Screen width divided by height. */
  aspect: number;
  /** Time in seconds of the picture now showing in each clip. */
  times: number[];
  /** Handheld sway, already scaled. */
  sway: Point;
  /** Reduced motion: no flights, plain crossfades. */
  still: boolean;
}

const PICTURE = 16 / 9;

export const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
export const smooth = (a: number, b: number, x: number) => {
  const t = clamp((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};
export const middle = (q: Point[]): Point => [(q[0][0] + q[2][0]) / 2, (q[0][1] + q[2][1]) / 2];
/** Where a point of the picture lands on the screen. */
export const onScreen = (v: View, p: Point): Point => [0.5 + (p[0] - v[0]) / v[2], 0.5 + (p[1] - v[1]) / v[3]];

function sizeAt(aspect: number, zoom: number): [number, number] {
  return [(aspect > PICTURE ? 1 : aspect / PICTURE) / zoom, (aspect > PICTURE ? PICTURE / aspect : 1) / zoom];
}

/** Look at a point without ever showing past the edge of the picture. */
export function cover(aspect: number, x: number, y: number, zoom: number): View {
  const [w, h] = sizeAt(aspect, zoom);
  return [clamp(x, w / 2, 1 - w / 2), clamp(y, h / 2, 1 - h / 2), w, h];
}

/** Zoom in while easing a point of the picture to the middle of the screen (k: 0 at rest, 1 centred). */
function flyTo(aspect: number, from: View, to: Point, zoom: number, k: number): View {
  const [w, h] = sizeAt(aspect, zoom);
  return [to[0] - ((to[0] - from[0]) / from[2]) * (1 - k) * w, to[1] - ((to[1] - from[1]) / from[3]) * (1 - k) * h, w, h];
}

function resting(shot: Shot, progress: number, { aspect, sway, still }: Conditions): View {
  const [x, y, zoom] = (aspect <= 1 && shot.upright) || shot.rest;
  return cover(aspect, x + sway[0], y + sway[1], zoom * (1 + (still ? 0 : progress * shot.push)));
}

/**
 * The next shot sits beyond the opening: small and far away at first, full size once we are through.
 * `size` is how much of the screen the opening fills, `at` is where it is.
 */
function beyond(end: View, size: number, at: Point, anchor: Point, far?: number): View {
  const x = size * 1.4;
  const s = x / Math.pow(1 + x ** 8, 0.125);
  const pull = far ?? clamp((1 - s) / 0.55);
  const from = onScreen(end, anchor);
  const shift = (k: 0 | 1) => (at[k] - 0.5 - (from[k] - 0.5) * s) * pull;
  return [end[0] - (shift(0) / s) * end[2], end[1] - (shift(1) / s) * end[3], end[2] / s, end[3] / s];
}

/** Everything the shader needs for one frame: `f` runs 0 to 1 from beat `i` to the next. */
export function frameAt(i: number, f: number, c: Conditions): Frame {
  const { aspect } = c;
  const [A, B] = [SHOTS[i], SHOTS[i + 1]];
  const a = resting(A, f, c);
  const b = resting(B, f - 1, c);
  const frame: Frame = {
    viewA: a, viewB: b, mode: Mode.fade, mix: 0,
    exposure: i === 0 ? lerp(1.42, 0.98, smooth(0.03, 0.4, f)) : i === 2 ? 1.1 : 1,
    saturation: i === 0 ? 1.32 : 1,
    grow: 0, hot: 0, rim: 0, dark: 0, gainA: 1, gainB: 0, spot: [0.5, 0.5], eye: [0.5, 0.5], corners: null,
  };
  if (c.still) return { ...frame, mix: smooth(0.35, 0.65, f) };

  const full = sizeAt(aspect, 1)[0];
  const e = Math.pow(smooth(0.09, 0.86, f), 1.25);
  const zoom = full / a[2];
  const end = cover(aspect, b[0], b[1], full / b[2]);
  const anchor = (aspect <= 1 && B.uprightAnchor) || B.anchor || [0.5, 0.5];

  if (i === 0) {
    const p = sun(c.times[0]);
    const view = flyTo(aspect, a, p, zoom * Math.pow(34, e), smooth(0, 0.7, e));
    const radius = 0.0192 * (1 + 2.2 * smooth(0.45, 1, e));
    Object.assign(frame, {
      mode: Mode.sun, spot: p, viewA: view, grow: radius, mix: e > 0.001 ? 1 : 0,
      hot: 1 - smooth(0.42, 0.72, f),
      rim: smooth(0.08, 0.45, f) * 0.95 * (1 - smooth(0.8, 0.9, f)),
      viewB: beyond(end, Math.max(0.16, ((2 * radius) / view[3]) * 0.7), onScreen(view, p), anchor),
    });
  } else if (i === 1 || i === 2) {
    const q = i === 1 ? trainDoor(c.times[1]) : officeWindow(c.times[2]);
    const p = middle(q);
    const view = flyTo(aspect, a, p, zoom * Math.pow(i === 1 ? 20 : 26, e), smooth(0, 0.72, e));
    const size = Math.max((q[2][1] - q[0][1]) / view[3], (q[1][0] - q[0][0]) / view[2]);
    Object.assign(frame, {
      mode: Mode.opening, corners: q, viewA: view, mix: smooth(0.07, 0.2, f),
      rim: smooth(0.1, 0.3, f) * (i === 1 ? 0.5 : 0.35) * (1 - smooth(0.7, 0.8, f)),
      grow: smooth(0.75, 1, e) * 0.03,
      viewB: beyond(end, size, onScreen(view, p), anchor),
    });
  } else if (i === 3) {
    const p = figure(c.times[3]);
    const view = flyTo(aspect, a, p, zoom * Math.pow(24, e), smooth(0, 0.6, e));
    Object.assign(frame, {
      mode: Mode.silhouette, spot: p, viewA: view, mix: smooth(0.07, 0.24, f),
      grow: Math.pow(smooth(0.42, 0.86, e), 2) * 0.13,
      hot: smooth(0.6, 0.84, f),
      viewB: beyond(end, 0.2 * Math.pow(24, e * 0.8), onScreen(view, p), anchor, 1 - smooth(0.56, 0.84, f)),
    });
  } else {
    const g = smooth(0.3, 0.9, f);
    const pull = Math.pow(24, g);
    const view = flyTo(aspect, end, CITY_LIGHT, ((full / end[2]) * 24) / pull, 1 - smooth(0.35, 1, g));
    const at = onScreen(view, CITY_LIGHT);
    const from = onScreen(a, FLAME);
    const k = smooth(0.08, 0.36, f);
    const [w, h] = sizeAt(aspect, (zoom * (1 + 0.35 * smooth(0.08, 0.3, f))) / pull);
    Object.assign(frame, {
      mode: Mode.flame, spot: FLAME, mix: 1, dark: smooth(0.08, 0.32, f), viewB: view, eye: at,
      viewA: [FLAME[0] - (lerp(from[0], at[0], k) - 0.5) * w, FLAME[1] - (lerp(from[1], at[1], k) - 0.5) * h, w, h],
      gainA: 1 - smooth(0.74, 0.88, f),
      gainB: smooth(0.36, 0.72, f),
    });
  }
  if (f <= 0.07 && i !== 4) frame.mix = 0;
  return frame;
}
