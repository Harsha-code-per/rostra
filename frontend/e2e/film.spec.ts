import { existsSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { cover, frameAt, middle, onScreen } from "../components/landing/film/camera";
import { createPacer } from "../components/landing/film/pacer";
import { SHOTS, trainDoor } from "../components/landing/film/shots";

/* The film's logic, checked without a browser. */

const conditions = (aspect: number, still = false) => ({ aspect, times: SHOTS.map(() => 1), sway: [0, 0] as [number, number], still });
const SCREENS = { phone: 390 / 844, tablet: 3 / 4, square: 1, laptop: 16 / 10, wide: 21 / 9 };

for (const [name, aspect] of Object.entries(SCREENS)) {
  test(`every flight is finite and lands exactly on the next shot (${name})`, () => {
    for (let i = 0; i < SHOTS.length - 1; i++) {
      for (let f = 0; f <= 1; f += 0.01) {
        const numbers = Object.values(frameAt(i, f, conditions(aspect))).flat(2).filter((n) => n !== null);
        expect(numbers.every(Number.isFinite)).toBe(true);
      }
      const landed = frameAt(i, 1, conditions(aspect)).viewB;
      if (i + 1 < SHOTS.length - 1) frameAt(i + 1, 0, conditions(aspect)).viewA.forEach((n, k) => expect(landed[k]).toBeCloseTo(n, 2));
    }
  });
}

test("the resting camera stays inside the slice that phones download", () => {
  for (const aspect of [SCREENS.phone, 4 / 5]) {
    SHOTS.forEach((shot, i) => {
      const [x, , w] = i < SHOTS.length - 1 ? frameAt(i, 0, conditions(aspect)).viewA : frameAt(i - 1, 1, conditions(aspect)).viewB;
      const [left, width] = shot.tall;
      expect(x - w / 2, shot.name).toBeGreaterThanOrEqual(left);
      expect(x + w / 2, shot.name).toBeLessThanOrEqual(left + width + 1e-9);
    });
  }
});

test("the camera never looks past the edge of the picture", () => {
  const [x, y, w, h] = cover(16 / 9, 0, 1, 1.2);
  expect(x - w / 2).toBeCloseTo(0);
  expect(y + h / 2).toBeCloseTo(1);
});

test("the train door ends up in the middle of the screen", () => {
  const { viewA } = frameAt(1, 0.86, conditions(16 / 9));
  const [x, y] = onScreen(viewA, middle(trainDoor(1)));
  expect(x).toBeCloseTo(0.5);
  expect(y).toBeCloseTo(0.5);
});

test("slow graphics get a smaller picture, a slow screen does not", () => {
  const run = (pacer: ReturnType<typeof createPacer>, ms: number) => { for (let i = 0; i < 30; i++) pacer.frame(ms); };
  const slowChip = createPacer();
  for (const ms of [40, 32, 26, 20, 20]) run(slowChip, ms);
  expect(slowChip.scale).toBeCloseTo(0.8 ** 3);
  const slowScreen = createPacer();
  for (let i = 0; i < 5; i++) run(slowScreen, 33);
  expect(slowScreen.scale).toBe(1);
  const fast = createPacer();
  run(fast, 16);
  expect(fast.scale).toBe(1);
});

test("every file the page can ask for exists", () => {
  const folder = path.resolve(__dirname, "../public/film/v1");
  const files = SHOTS.flatMap(({ name }) => {
    const sizes = name === "lamp" ? ["tall", "1080"] : ["tall", "1080", "1440"];
    return [`${name}-tall.webp`, `${name}-1080.webp`, ...sizes.flatMap((s) => [`${name}-${s}.av1.mp4`, `${name}-${s}.h264.mp4`])];
  });
  for (const file of [...files, "poster-tall.webp", "poster-1080.webp"]) expect(existsSync(path.join(folder, file)), file).toBe(true);
});
