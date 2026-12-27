const SAMPLE = 30;
const SLOW = 21; // ms per frame: below about 48 frames a second
const STEP = 0.8;
const SMALLEST = 0.5;

/** Lowers the drawing resolution on slow graphics chips until the film runs smoothly. */
export function createPacer(scale = 1) {
  let frames = 0, total = 0, previous = Infinity, settled = false;
  return {
    scale,
    /** Takes the length of the last frame in ms, and says whether `scale` changed. */
    frame(ms: number): boolean {
      if (settled || ms > 250) return false; // over 250 the tab was in the background
      total += Math.min(ms, 50); // one hiccup while a video loads says little about the chip
      if (++frames < SAMPLE) return false;
      const average = total / frames;
      frames = total = 0;
      if (average > previous * 0.92) {
        // The last step did not help, so the screen itself is slow (30 Hz, battery saver): take the sharpness back.
        settled = true;
        this.scale /= STEP;
        return true;
      }
      if (average <= SLOW || this.scale * STEP < SMALLEST) {
        previous = Infinity;
        return false;
      }
      previous = average;
      this.scale *= STEP;
      return true;
    },
  };
}
