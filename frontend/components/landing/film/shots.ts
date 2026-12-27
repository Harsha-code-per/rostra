/** What was filmed, where the camera rests, and where in each picture it can fly through. All positions are 0 to 1. */
export type Point = [x: number, y: number];

export interface Shot {
  name: "dawn" | "train" | "office" | "beach" | "lamp" | "night";
  /** Where the camera rests, and how close. */
  rest: [x: number, y: number, zoom: number];
  /** The resting place on an upright screen, which sees only a slice of the picture. */
  upright?: [x: number, y: number, zoom: number];
  /** Slow push-in while resting. */
  push: number;
  rate: number;
  /** The point that lines up with the opening we arrive through. */
  anchor?: Point;
  uprightAnchor?: Point;
  /** Left edge and width of the slice in the `tall` files. Same numbers as scripts/encode_film.py. */
  tall: [left: number, width: number];
}

export const SHOTS: Shot[] = [
  { name: "dawn", rest: [0.51, 0.56, 1.15], push: 0.05, rate: 1, tall: [0.26, 0.5] },
  { name: "train", rest: [0.53, 0.5, 1.08], push: 0.05, rate: 0.8, anchor: [0.525, 0.47], tall: [0.3, 0.7] },
  { name: "office", rest: [0.62, 0.5, 1.08], upright: [0.8, 0.5, 1.08], uprightAnchor: [0.79, 0.5], push: 0.04, rate: 0.8, tall: [0.55, 0.45] },
  { name: "beach", rest: [0.48, 0.5, 1.07], push: 0.04, rate: 0.8, tall: [0.24, 0.52] },
  { name: "lamp", rest: [0.4, 0.5, 1.22], upright: [0.5, 0.64, 1.39], push: 0.05, rate: 1, anchor: [0.4915, 0.5], tall: [0.25, 0.5] },
  { name: "night", rest: [0.5, 0.5, 1.08], push: 0.05, rate: 0.8, tall: [0.25, 0.5] },
];

/** Minutes past midnight at each beat, for the clock in the corner. */
export const CLOCK = [372, 542, 1088, 1105, 1215, 1360];

const px = (x: number, y: number): Point => [x / 1920, y / 1080];

/* The ways through, measured frame by frame in the footage. `t` is the clip's own time in seconds. */
export const sun = (t: number): Point => [0.5144, 0.36 + Math.min(t, 11) * 0.00084];

export function trainDoor(t: number): Point[] {
  const d = -1.8 * (t + 0.2);
  return [px(1572 + d, 444), px(1706 + d, 428), px(1698 + d, 738), px(1564 + d, 698)];
}

export function officeWindow(t: number): Point[] {
  const q = 1 - Math.abs(t / 2.4 - 1); // the clip plays forwards, then backwards
  return [px(1667.5 + q, 271 + q * 7), px(1784, 267.5 + q * 7), px(1784, 519 + q * 7), px(1667.5 + q, 518.5 + q * 7.5)];
}

const FIGURE_X = [0.5096, 0.5043, 0.5032, 0.5061, 0.5071, 0.5048, 0.5034, 0.5047, 0.5096];
export function figure(t: number): Point {
  const s = Math.min(Math.max(t, 0), 7.9);
  const i = Math.floor(s);
  return [FIGURE_X[i] + (FIGURE_X[i + 1] - FIGURE_X[i]) * (s - i) - 0.001, 0.603];
}

export const FLAME: Point = [0.4915, 0.497];
export const CITY_LIGHT: Point = [0.47, 0.66];
