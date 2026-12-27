import { SHOTS } from "./shots";

const BASE = "/film/v1";
type Size = "tall" | "1080" | "1440";
export type Quality = { size: Size; codec: "av1" | "h264" };

const COUNTS_FRAMES = "requestVideoFrameCallback" in HTMLVideoElement.prototype;
const CODECS = { av1: "av01.0.12M.10", h264: "avc1.640033" };
const SIZES: Record<Size, [width: number, height: number]> = { tall: [1140, 1280], "1080": [1920, 1080], "1440": [2560, 1440] };

export const stillUrl = (shot: number, upright: boolean) => `${BASE}/${SHOTS[shot].name}-${upright ? "tall" : "1080"}.webp`;

export function videoUrl(shot: number, { size, codec }: Quality) {
  const { name } = SHOTS[shot];
  return `${BASE}/${name}-${name === "lamp" && size === "1440" ? "1080" : size}.${codec}.mp4`; // the lamp was filmed in 1080p
}

interface Connection {
  saveData?: boolean;
  effectiveType?: string;
}

/** The sharpest footage this screen can show and this device can play. Null means photographs only. */
export async function chooseQuality(upright: boolean): Promise<Quality | null> {
  const connection = (navigator as Navigator & { connection?: Connection }).connection;
  if (connection?.saveData || /2g|3g/.test(connection?.effectiveType ?? "")) return null;
  const pixels = Math.min(innerWidth / (16 / 9), innerHeight) * Math.min(devicePixelRatio, 2);
  const sizes: Size[] = upright ? ["tall"] : pixels > 900 ? ["1440", "1080"] : ["1080"];
  const smallest = sizes[sizes.length - 1];
  try {
    // First choice: whatever the video chip plays by itself, sharpest and lightest file first.
    for (const size of sizes) {
      for (const codec of ["av1", "h264"] as const) {
        const { smooth, powerEfficient } = await canPlay(size, codec);
        if (smooth && powerEfficient) return { size, codec };
      }
    }
    // Computers can decode AV1 on the processor. Phones would drain their battery doing it.
    if (!matchMedia("(pointer: coarse)").matches && (await canPlay(smallest, "av1")).smooth) return { size: smallest, codec: "av1" };
  } catch {
    // Older browsers cannot answer; every browser plays H.264.
  }
  return { size: smallest, codec: "h264" };
}

/** Browsers are sometimes too optimistic: the next lighter footage for when the film runs slowly, if there is any. */
export const lighter = (quality: Quality | null): Quality | null => (quality?.size === "1440" ? { ...quality, size: "1080" } : null);

function canPlay(size: Size, codec: Quality["codec"]) {
  const [width, height] = SIZES[size];
  const video = { contentType: `video/mp4; codecs="${CODECS[codec]}"`, width, height, bitrate: 4_000_000, framerate: 30 };
  return navigator.mediaCapabilities.decodingInfo({ type: "file", video });
}

/** One clip: a photograph until its video can play, and the time of the frame that is on screen. */
export class Clip {
  time = 0;
  video: HTMLVideoElement | null = null;
  private live = false;
  private fresh = false;
  private blocked = false;
  private request: AbortController | null = null;
  private still: Promise<void> | null = null;

  constructor(
    private readonly shot: number,
    private readonly show: (picture: TexImageSource) => void,
  ) {}

  /** Loads the photograph once; a missing one leaves the scene dark, and the words still work. */
  loadStill(url: string): Promise<void> {
    return (this.still ??= (async () => {
      const image = new Image();
      image.src = url;
      await image.decode();
      if (!this.live) this.show(image);
    })().catch(() => {}));
  }

  /** Starts loading the video; calling it again while it loads or plays does nothing. */
  open(quality: Quality) {
    if (this.request) return;
    this.request = new AbortController();
    const video = document.createElement("video");
    video.muted = video.playsInline = video.loop = true;
    video.preload = "auto";
    video.addEventListener("loadeddata", () => {
      video.playbackRate = SHOTS[this.shot].rate;
      this.video = video;
      this.fresh = true;
      this.watch(video);
    }, { once: true });
    this.attach(video, videoUrl(this.shot, quality), this.request.signal).catch(() => {
      // Offline or cancelled: the photograph stays, and nothing on the page depends on the video.
    });
  }

  private async attach(video: HTMLVideoElement, url: string, signal: AbortSignal) {
    signal.addEventListener("abort", () => {
      video.pause();
      if (video.src.startsWith("blob:")) URL.revokeObjectURL(video.src);
      video.removeAttribute("src");
      video.load(); // hands the decoder back; phones only have a few
    });
    if (this.shot > 0) {
      video.src = url;
      return;
    }
    // The sunrise is scrubbed by scrolling, so it has to be in memory as a whole.
    const response = await fetch(url, { signal });
    if (!response.ok) return;
    const file = await response.blob();
    if (signal.aborted) return;
    video.src = URL.createObjectURL(file);
    await video.play(); // Safari shows no frames of a video that never played
    video.pause();
  }

  /** Marks real new frames, so a 25 fps clip is not copied to the graphics chip 60 or 120 times a second. */
  private watch(video: HTMLVideoElement) {
    if (!COUNTS_FRAMES) return;
    const next = () => {
      if (this.video !== video) return;
      this.fresh = true;
      video.requestVideoFrameCallback(next);
    };
    video.requestVideoFrameCallback(next);
  }

  close() {
    this.request?.abort();
    this.request = this.video = null;
    this.live = this.blocked = false;
  }

  /** Plays or pauses, and shows the newest frame. */
  update(visible: boolean) {
    const { video } = this;
    if (!video) return;
    if (this.shot > 0) {
      if (visible && video.paused && !this.blocked) video.play().catch(() => (this.blocked = true)); // low power mode
      if (!visible && !video.paused) video.pause();
    }
    const changed = COUNTS_FRAMES ? this.fresh : video.currentTime !== this.time;
    if (!visible || !changed || video.seeking || video.readyState < 2) return;
    this.fresh = false;
    this.live = true;
    this.time = video.currentTime;
    this.show(video);
  }

  /** A tap lets the browser play what low power mode refused. */
  unblock() {
    this.blocked = false;
  }

  scrubTo(time: number) {
    if (this.video && !this.video.seeking && Math.abs(time - this.video.currentTime) > 0.03) this.video.currentTime = time;
  }
}
