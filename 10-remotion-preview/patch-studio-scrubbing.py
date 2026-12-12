"""Keep source-resolution decoded frames for paused seeking in the local Studio."""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent
MEDIA = ROOT / "node_modules/@remotion/media"
MARKER = "studioScrubFrameBudget"

CACHE = """
// Keep one source at a time and free its bitmaps when leaving the composition.
const studioScrubFrameBudget = ((globalThis.navigator?.deviceMemory ?? 4) >= 8 ? 832 : 320) * 1024 * 1024;
let activeStudioScrubCache = null;
const makeStudioScrubCache = (sink, track, onDispose) => {
  const frames = [];
  let timer = null;
  let bytes = 0;
  let disposed = false;
  const dispose = () => {
    if (disposed) return;
    disposed = true;
    onDispose();
    clearTimeout(timer);
    for (const frame of frames) frame.canvas.close();
    frames.length = 0;
    if (activeStudioScrubCache === dispose) activeStudioScrubCache = null;
  };
  const warm = async () => {
    const start = await track.getFirstTimestamp();
    if (disposed) return;
    let frameCanvas;
    for await (const frame of sink.samples(start, start + 12)) {
      try {
        if (disposed) break;
        const size = frame.displayWidth * frame.displayHeight * 4;
        if (bytes + size > studioScrubFrameBudget) break;
        if (!frameCanvas || frameCanvas.width !== frame.displayWidth || frameCanvas.height !== frame.displayHeight) {
          frameCanvas = new OffscreenCanvas(frame.displayWidth, frame.displayHeight);
        }
        const ctx = frameCanvas.getContext("2d");
        if (!ctx) break;
        frame.draw(ctx, 0, 0, frameCanvas.width, frameCanvas.height);
        const image = frameCanvas.transferToImageBitmap();
        frames.push({canvas: image, timestamp: frame.timestamp, duration: frame.duration});
        bytes += size;
      } finally {
        frame.close();
      }
    }
  };
  activeStudioScrubCache?.();
  activeStudioScrubCache = dispose;
  timer = setTimeout(() => void warm().catch(dispose), 200);
  return {
    dispose,
    getFrame(time) {
      let first = 0;
      let last = frames.length;
      while (first < last) {
        const mid = Math.floor((first + last) / 2);
        if (hasFrameStarted(frames[mid].timestamp, time)) first = mid + 1;
        else last = mid;
      }
      // A successor confirms the requested time is inside the decoded range.
      return first < frames.length ? frames[first - 1] : undefined;
    }
  };
};
"""

def replace_once(source, old, new):
    if source.count(old) != 1:
        raise RuntimeError(f"Unexpected @remotion/media source: {old[:100]}")
    return source.replace(old, new, 1)


def main():
    package = json.loads((MEDIA / "package.json").read_text(encoding="utf-8"))
    if package["version"] != "4.0.543":
        raise RuntimeError("Review the Studio seek patch for the installed Remotion version.")
    target = MEDIA / "dist/esm/index.mjs"
    source = target.read_text(encoding="utf-8")
    if MARKER in source:
        return
    source = replace_once(
        source,
        'import { VideoSampleSink } from "mediabunny";\nimport { Internals as Internals7 } from "remotion";',
        'import { VideoSampleSink } from "mediabunny";\n'
        'import { Internals as Internals7, getRemotionEnvironment as getScrubEnvironment } from "remotion";',
    )
    source = replace_once(source, "var videoIteratorManager = async ({", CACHE + "\nvar videoIteratorManager = async ({")
    source = replace_once(
        source,
        "  const videoSink = new VideoSampleSink(videoTrack);\n  const prewarmedVideoIteratorCache",
        "  const videoSink = new VideoSampleSink(videoTrack);\n"
        "  let studioScrubCache = null;\n"
        "  let lastStudioScrubFrame = null;\n"
        "  const canCacheStudioFrames = getScrubEnvironment().isStudio && Object.keys(frameSize).length === 0;\n"
        "  const prewarmedVideoIteratorCache",
    )
    source = replace_once(
        source,
        "    continuousPlayback\n  }) => {\n    if (!videoFrameIterator) {",
        """    continuousPlayback
  }) => {
    if (canCacheStudioFrames && !destroyed && !isPlaying && !nonce.isStale()
        && context && canvas && getEffects().length === 0 && !getOnVideoFrameCallback()) {
      studioScrubCache ??= makeStudioScrubCache(videoSink, videoTrack, () => {
        if (lastDrawnFrame === lastStudioScrubFrame) clearLastDrawnFrame();
        lastStudioScrubFrame = null;
      });
      const frame = studioScrubCache.getFrame(newTime);
      if (frame) {
        // The native iterator did not move. Let the next uncached seek position it.
        currentSeek = null;
        lastStudioScrubFrame = frame;
        await drawFrame(frame, newTime);
        return;
      }
    }
    if (!videoFrameIterator) {""",
    )
    source = replace_once(
        source,
        "      destroyed = true;\n      releaseSink();",
        "      destroyed = true;\n      studioScrubCache?.dispose();\n      releaseSink();",
    )
    target.write_text(source, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
