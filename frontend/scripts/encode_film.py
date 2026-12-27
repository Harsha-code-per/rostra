"""Cut the landing page film from the original clips.

    gh release download landing-film-sources -D /tmp/film-src
    python3 frontend/scripts/encode_film.py /tmp/film-src

Needs ffmpeg with libsvtav1 and libx264. Writes frontend/public/film/v1; bump the version in here
and in components/landing/film/footage.ts when the pictures change, because browsers cache them for a year.
The camera follows positions measured in these exact cuts (shots.ts), so keep the in and out points.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "public" / "film" / "v1"


def ping_pong(end: float) -> str:
    return f"trim=0:{end},setpts=PTS-STARTPTS,split[p][q];[q]reverse[r];[p][r]concat"


def seamless(start: float, end: float, fade: float) -> str:
    """Dissolve the end of the clip into its own beginning, so the loop has no visible cut."""
    return (
        f"trim={start}:{end},setpts=PTS-STARTPTS,split[p][q];[p]trim=0:{fade},setpts=PTS-STARTPTS[head];"
        f"[q]trim={fade},setpts=PTS-STARTPTS[body];[body][head]xfade=duration={fade}:offset={end - start - 2 * fade}"
    )


# name: (input options, cut, left edge and width of the part a portrait screen can see (same as `tall` in shots.ts),
#        AV1 and H.264 quality: higher is smaller. Moving water and city lights hide compression well.)
CLIPS = {
    "dawn": (["-ss", "8", "-t", "21"], "fps=25", (0.26, 0.5), (42, 29)),
    "train": ([], seamless(0, 7.8, 0.7), (0.3, 0.7), (40, 28)),
    "office": ([], ping_pong(2.4), (0.55, 0.45), (38, 27)),
    "beach": ([], seamless(2, 11, 1.2), (0.24, 0.52), (47, 31)),
    "lamp": ([], seamless(0, 11, 1), (0.25, 0.5), (36, 26)),
    "night": ([], "fps=30," + ping_pong(6), (0.25, 0.5), (42, 29)),
}
SIZES = {"tall": 1280, "1080": 1080, "1440": 1440}
CODECS = {
    "av1": ["-c:v", "libsvtav1", "-preset", "5", "-pix_fmt", "yuv420p10le"],
    "h264": ["-c:v", "libx264", "-preset", "slow", "-pix_fmt", "yuv420p"],
}


def ffmpeg(*args: object) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def encode(name: str, source: Path, tmp: Path) -> None:
    before, cut, (left, width), quality = CLIPS[name]
    master, native = tmp / f"{name}.mkv", 1080 if name == "lamp" else 1440
    ffmpeg(*before, "-i", source, "-filter_complex", f"[0:v]scale=-2:{native}:flags=lanczos,cas=0.5,{cut}[o]", "-map", "[o]",
           "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", 8, "-pix_fmt", "yuv420p", master)
    # Scrolling scrubs the sunrise backwards and forwards, so it needs a keyframe every few frames.
    scrub = {"av1": ["-g", "8", "-svtav1-params", "pred-struct=1"], "h264": ["-g", "8", "-bf", "0"]} if name == "dawn" else {}
    for size, height in SIZES.items():
        if height > native and size != "tall":
            continue
        crop = f"crop=iw*{width}:ih:iw*{left}:0," if size == "tall" else ""
        scale = f"{crop}scale=-2:{height}:flags=lanczos"
        for (codec, options), crf in zip(CODECS.items(), quality):
            ffmpeg("-i", master, "-vf", scale, *options, "-crf", crf, *scrub.get(codec, []), "-movflags", "+faststart", OUT / f"{name}-{size}.{codec}.mp4")
        if size != "1440":
            ffmpeg("-i", master, "-frames:v", 1, "-vf", scale, "-quality", 80, OUT / f"{name}-{size}.webp")
            if name == "dawn":  # the first paint, graded like the shader grades it so the hand-over is invisible
                grade = "lutrgb=" + ":".join(f"{c}='255*pow(val/255,1.42)'" for c in "rgb") + ",hue=s=1.32"
                ffmpeg("-i", master, "-frames:v", 1, "-vf", f"{scale},format=gbrp,{grade}", "-quality", 80, OUT / f"poster-{size}.webp")
    print(name, "done", flush=True)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for clip in sys.argv[2:] or CLIPS:
            encode(clip, Path(sys.argv[1]) / f"{clip}.mp4", Path(tmp))
