"""Capture actual Chromium paint events. FFmpeg resamples them on a 16 fps timeline."""

import base64
import json
import shutil
import subprocess
from contextlib import contextmanager

from walkthrough_checks import require

OVERLAY = """() => {
  const cursor = document.createElement('div');
  cursor.id = 'demo-cursor';
  cursor.style.cssText = `position:fixed; top:0; left:0; z-index:2147483647; pointer-events:none;
    width:16px; height:16px; border:2px solid white; border-radius:50%; background:#7446df;
    box-shadow:0 0 0 4px #7044dd42; transform:translate(-40px,-40px)`;
  const caption = document.createElement('div');
  caption.id = 'demo-caption';
  caption.style.cssText = `position:fixed; bottom:9px; left:12px; z-index:2147483646; pointer-events:none;
    padding:8px 16px; border-radius:8px; background:#251c40; color:white; font:600 16px system-ui;
    box-shadow:0 2px 8px #22183a33`;
  document.body.append(cursor, caption);
  document.addEventListener('mousemove', e => {
    cursor.style.transform = 'translate(' + (e.clientX-8) + 'px,' + (e.clientY-8) + 'px)';
  });
}"""


TICK = """() => {
  let tick = document.getElementById('demo-tick');
  if (!tick) {
    tick = document.createElement('div');
    tick.id = 'demo-tick';
    tick.style.cssText = 'position:fixed; right:0; bottom:0; width:1px; height:1px; background:#7C3AED; ' +
      'z-index:2147483647; pointer-events:none';
    document.body.append(tick);
  }
  tick.style.opacity = tick.style.opacity === '0.02' ? '0.01' : '0.02';
}"""


# The part of an element inside every clipping ancestor and the viewport.
VISIBLE = """el => {
  const r = el.getBoundingClientRect();
  let [x0, y0, x1, y1] = [r.left, r.top, r.right, r.bottom];
  for (let p = el.parentElement; p; p = p.parentElement) {
    const s = getComputedStyle(p);
    if (/(auto|scroll|hidden|clip)/.test(s.overflowX + s.overflowY)) {
      const q = p.getBoundingClientRect();
      [x0, y0, x1, y1] = [Math.max(x0, q.left), Math.max(y0, q.top), Math.min(x1, q.right), Math.min(y1, q.bottom)];
    }
  }
  [x0, y0, x1, y1] = [Math.max(x0, 0), Math.max(y0, 0), Math.min(x1, innerWidth), Math.min(y1, innerHeight)];
  return {x: x0, y: y0, width: Math.max(0, x1 - x0), height: Math.max(0, y1 - y0)};
}"""


class Cursor:
    def __init__(self, page, timestamps, journal):
        self.page = page
        self.x, self.y = 110, 160
        self.frames = timestamps
        self.journal = journal

    def _log(self, **event):
        # Written as it happens, so the timeline can be rebuilt after a crash.
        self.journal.write(json.dumps(event) + "\n")
        self.journal.flush()

    def discard_since(self, start):
        """Leave out every frame painted since frame index ``start``."""
        self._log(cut=[start, len(self.frames)])

    def reload(self):
        """Reload the page; the screencast continues and the overlay is added again."""
        self.page.reload()
        self.page.evaluate(OVERLAY)
        self.page.mouse.move(self.x, self.y)

    @contextmanager
    def fast_forward(self, seconds=0.6, label=None):
        """Show everything painted inside the block, such as a provider wait, in ``seconds``.
        ``label`` names the wait for post-production, for example a thinking indicator."""
        start = len(self.frames)
        yield
        self._log(fast=[start, len(self.frames), seconds], label=label)

    def _tick(self):
        """Return the index of a frame painted now: post-production times events by frames,
        and a still page paints none. The 1 px change is invisible in the video."""
        index = len(self.frames)
        self.page.evaluate(TICK)
        self.page.wait_for_timeout(60)
        return index

    def mark(self, name):
        self._log(mark=name, frame=self._tick())

    def caption(self, text):
        self.page.evaluate("text => document.getElementById('demo-caption').textContent = text", text)
        self._log(caption=text, frame=self._tick())

    def rects(self, targets):
        """Journal the viewport rect of each visible locator in ``targets`` (name -> locator)."""
        boxes = {}
        for name, locator in targets.items():
            first = locator.first
            if first.count() and first.is_visible():
                boxes[name] = first.evaluate(VISIBLE)
        self._log(rects=boxes, frame=len(self.frames))

    @contextmanager
    def callout(self, name, locator, zoom=1.0, text=False):
        """Journal ``locator``'s rect when the block starts and ends, for a post-production
        highlight (and a zoom when ``zoom`` > 1) over the frames painted inside the block.
        With ``text``, also journal its text, for example usage figures the edit counts up."""
        start, box = self._tick(), locator.evaluate(VISIBLE)
        require(box["width"] and box["height"], f"Callout target {name} is not on screen.")
        shown = {"text": locator.inner_text()} if text else {}
        yield
        self._log(
            callout=name, start=start, end=self._tick(), box=box, box_end=locator.evaluate(VISIBLE), zoom=zoom, **shown
        )

    def nodes(self, locator, before=frozenset(), kind="canvas"):
        """Journal the visible rects of the elements in ``locator`` whose ``data-id`` is not in
        ``before``, left to right, for the edit to highlight them in that order: ``canvas``
        nodes pop in, ``map`` nodes of a proposal's preview are walked through."""
        boxes = [el.evaluate(VISIBLE) for el in locator.all() if el.get_attribute("data-id") not in before]
        boxes = sorted((b for b in boxes if b["width"] and b["height"]), key=lambda b: (b["x"], b["y"]))
        self._log(nodes=boxes, kind=kind, frame=self._tick())

    def point(self, locator):
        box = locator.bounding_box()
        if not box:
            return
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        # Post-production draws the glide from the journal when the page cursor is hidden.
        self._log(move=[self.x, self.y, x, y], frame=self._tick())
        for i in range(1, 9):
            t = i / 8
            ease = t * t * (3 - 2 * t)
            self.page.mouse.move(self.x + (x - self.x) * ease, self.y + (y - self.y) * ease)
            self.page.wait_for_timeout(20)
        self.x, self.y = x, y


def fitted(folder, fit=None):
    """Return the fitted on-screen seconds of each journaled frame in ``folder`` and the events.
    ``fit`` overrides the take's target length; ``math.inf`` keeps the recorded pace.

    Works on the files alone, so a take that stopped early can still be edited.
    """
    timestamps = [float(t) for t in (folder / "timestamps.txt").read_text().split()]
    events = [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()]
    require(timestamps, "Chromium captured no frames.")
    options = events[0]
    # Keep real motion and compress pauses with no visual changes during fitting.
    intervals = [min(options["max_still"], max(0.015, b - a)) for a, b in zip(timestamps, timestamps[1:])]
    intervals.append(options["hold"])
    for start, end, seconds in (e["fast"] for e in events if "fast" in e):
        # The frame before the block stays on screen until the block paints its first frame.
        span = range(max(start - 1, 0), min(max(end - 1, start), len(intervals)))
        total = sum(intervals[i] for i in span)
        for i in span:
            intervals[i] *= min(1.0, seconds / total)
    for start, end in (e["cut"] for e in events if "cut" in e):
        for i in range(start, min(end, len(intervals))):
            intervals[i] = 0.0
    scale = min(1.0, (fit or options["fit"]) / sum(intervals))
    return [i * scale for i in intervals], events


def write_timeline(folder):
    """Fit ``folder``'s journaled frames into ``timeline.txt``; return marks in output seconds."""
    durations, events = fitted(folder)
    marks = {e["mark"]: sum(durations[: e["frame"]]) for e in events if "mark" in e}
    lines = []
    for i, duration in enumerate(durations):
        if duration:
            lines += [f"file frame{i:05}.png", f"duration {duration:.4f}"]
    lines.append(f"file frame{len(durations) - 1:05}.png")
    (folder / "timeline.txt").write_text("\n".join(lines) + "\n")
    return marks


@contextmanager
def recording(page, gif, work, *, fit=24.0, max_still=2.0, hold=2.3):
    """Record paint events into ``work/frames``, journal them, and write ``timeline.txt``,
    also when the block fails. Encode a GIF when ``gif`` is a path; with None the caller
    encodes the timeline and reads the fitted marks from ``cursor.marks``."""
    ffmpeg = shutil.which("ffmpeg")
    require(ffmpeg, "Recording requires FFmpeg on PATH.")
    folder = work / "frames"
    folder.mkdir()
    page.evaluate(OVERLAY)
    session = page.context.new_cdp_session(page)
    timestamps = []
    clock = (folder / "timestamps.txt").open("a")
    journal = (folder / "events.jsonl").open("a")
    journal.write(json.dumps({"fit": fit, "max_still": max_still, "hold": hold}) + "\n")

    def frame(event):
        path = folder / f"frame{len(timestamps):05}.png"
        path.write_bytes(base64.b64decode(event["data"]))
        timestamps.append(event["metadata"]["timestamp"])
        clock.write(f"{timestamps[-1]}\n")
        clock.flush()
        session.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})

    session.on("Page.screencastFrame", frame)
    session.send("Page.startScreencast", {"format": "png", "everyNthFrame": 1})
    cursor = Cursor(page, timestamps, journal)
    try:
        yield cursor
    finally:
        try:
            session.send("Page.stopScreencast")
            session.detach()
        finally:
            clock.close()
            journal.close()
            if timestamps:
                cursor.marks = write_timeline(folder)
    if gif is None:
        return
    subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "1",
            "-i",
            "timeline.txt",
            "-filter_complex_threads",
            "1",
            "-filter_complex",
            "fps=16,scale=1040:-2:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
            "-loop",
            "0",
            str(gif.resolve()),
        ],
        cwd=folder,
        check=True,
        timeout=180,
    )
