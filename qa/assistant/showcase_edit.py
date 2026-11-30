"""Archive and edit a recorded showcase take into the launch cut.

The edit opens on the product: the poster frame under a headline, then a time-lapse of the
cut's build-up. It adds a chapter progress bar and wipes between chapters, word-by-word
captions, eased highlight and zoom callouts, click ripples, the sent request as an inset,
a count-up of journaled usage figures, new nodes highlighted in order, the pointer, a thinking
indicator over provider waits, crossfades over cut retries and an outro over the product.
Every position comes from the rects, clicks and events journaled during the take. It reads
only the archived master and journal, so it makes no provider calls and a kept take can be
edited again:

    python showcase_edit.py archive <take folder> <new raw folder>
    python showcase_edit.py edit <raw folder> <new edit folder> [font.ttf] [--cut build|diagnose]

``--cut`` renders one video from consecutive scenes of the take, named by their marks, with
its own headline, poster and outro; without it the whole take is one video.
"""

import bisect
import colorsys
import json
import math
import os
import re
import shutil
import subprocess
import sys
from collections import OrderedDict
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from smooth_recording import fitted
from walkthrough_checks import require

W, H, FPS = 1280, 800, 24
# The default opener: HOLD seconds on the poster frame, a LAPSE second time-lapse back up to it
# and a WIPE into the first scene. A cut's "opener" overrides the three.
HOLD, LAPSE, OUTRO, FADE, WIPE = 0.6, 2.0, 3.2, 0.35, 0.4
EFFECTS = frozenset({"inset", "progress", "wipe", "count", "pops", "walk", "ripple"})
# A story cut keeps the recorded pace, holds each caption for CAPTION[0] s plus CAPTION[1] s a
# word, keeps a sent request on screen and shows one effect at a time.
CAPTION = (1.5, 0.3)
STORY = {
    "opener": (1.5, 0.0, 0.0),
    "effects": frozenset({"pops", "walk", "ripple"}),
    "pace": {"fit": math.inf, "caption": CAPTION, "after": {"prompt": 2.0}, "hold": {"flow map": 6.0}},
}
GLIDE, RIPPLE, PIP_MAX, BAND = 0.28, 0.45, 4.0, 132
FULL_CRF, LANDING_CRF, WEBM_CRF = 18, 31, 50
MASTER, MASTER_CRF, MASTER_FPS = "raw-master.mp4", 12, 30
# Size budgets of the published files, in bytes.
BUDGET = {"showcase.mp4": 4_000_000, "showcase.webm": 3_000_000, "showcase.gif": 6_000_000}
# The README GIF keeps the opener, the chapters up to GIF["until"] and the outro.
GIF = {"fps": 6, "width": 864, "colors": 64, "until": "Undo any change"}
# Each cut is consecutive scene marks of a take; only a cut with "gif" makes the README GIF.
# Its poster and first frame is the take at the middle of the cut's ``poster`` callout: the name
# and its zero-based occurrence in the cut.
CUTS = {
    # The build story from a take recorded before the story script: its first two scenes, without
    # the usage detail and the task picker, as three beats.
    "story": {
        **STORY,
        "title": "Build with the assistant",
        "headline": ("Describe a flow.", "Review it.", "Apply it."),
        "poster": ("end", 0),
        "scenes": ("Describe the flow", "Review before you apply"),
        "pace": {
            **STORY["pace"],
            "drop": [("Each reply shows its token usage", "Nothing changes until you apply")],
            "skip": {"modes"},
            "beats": [
                ("Ask", "mark", "Describe the flow"),
                ("Review", "caption", "A proposal: nodes, settings and checks"),
                ("Apply", "caption", "Nothing changes until you apply"),
            ],
        },
        "gif": True,
    },
    # The stories of a take recorded by showcase_video.py, one scene mark per beat.
    "build": {
        **STORY,
        "title": "Build with the assistant",
        "headline": ("Describe a flow.", "Review it.", "Apply it."),
        "poster": ("end", 0),
        "scenes": ("Ask", "Review", "Apply", "Run it"),
        "gif": True,
    },
    "diagnose": {
        **STORY,
        "title": "Diagnose and repair",
        "headline": ("See why it failed.", "Fix it in one click."),
        "poster": ("diagnosis", 0),
        "scenes": ("The run fails", "Diagnose", "Fix", "Run passes"),
        "gif": False,
    },
}


def hsl(h, s, light):
    return tuple(round(c * 255) for c in colorsys.hls_to_rgb(h / 360, light / 100, s / 100))


VIOLET = hsl(262, 83, 58)  # The app's light primary.
ACCENT = hsl(263, 84, 68)  # The app's dark accent.
INK, MUTED, PAPER = (31, 25, 51), (84, 78, 104), (250, 249, 253)
TITLE = "Ciaren Flow assistant"
OUTRO_LINES = ("Free and open source. Start in one command.", "pip install ciaren", "ciaren.com")


def ease(t):
    t = min(1.0, max(0.0, t))
    return 4 * t**3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def ease_out(t):
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3


class Fonts:
    """Inter (variable) when given, else the system UI font."""

    def __init__(self, path):
        candidates = [path, os.environ.get("CIAREN_SHOWCASE_FONT"), "C:/Windows/Fonts/segoeui.ttf"]
        self.path = next((p for p in candidates if p and Path(p).is_file()), None)
        require(self.path, "No UI font found; pass a .ttf path.")
        mono = Path(self.path).with_name("JetBrainsMono[wght].ttf")
        self.mono = str(mono) if mono.is_file() else "C:/Windows/Fonts/consola.ttf"
        self.cache = {}

    def get(self, size, weight=600, mono=False):
        key = (size, weight, mono)
        if key not in self.cache:
            font = ImageFont.truetype(self.mono if mono else self.path, size)
            try:
                axes = font.get_variation_axes()
            except OSError:
                axes = []  # A static font has no axes.
            values = []
            for axis in axes:
                name = axis["name"].decode() if isinstance(axis["name"], bytes) else str(axis["name"])
                wanted = weight if "weight" in name.lower() else size
                values.append(min(max(wanted, axis["minimum"]), axis["maximum"]))
            if values:
                font.set_variation_by_axes(values)
            self.cache[key] = font
        return self.cache[key]


def pill(layer, xy, text, font, *, fill, color, alpha=1.0, pad=(18, 10), radius=12, bar=None):
    """Draw text on a rounded pill at ``xy`` (top-left); return the pill's box."""
    draw = ImageDraw.Draw(layer)
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    inset = 8 if bar else 0
    width, height = right - left + 2 * pad[0] + inset, bottom - top + 2 * pad[1]
    x, y = xy
    box = (x, y, x + width, y + height)
    a = round(255 * alpha)
    draw.rounded_rectangle(box, radius, fill=(*fill, round((0.95 if fill == INK else 1.0) * a)))
    if bar:
        draw.rounded_rectangle((x, y, x + 5, y + height), 2, fill=(*bar, a))
    draw.text((x + pad[0] + inset - left, y + pad[1] - top), text, font=font, fill=(*color, a))
    return box


class Master:
    """The frames of an archived master, one video frame per captured frame, decoded in order.

    Frames are read forward from one FFmpeg process; an earlier frame that is no longer among
    the last ``keep`` decoded restarts the decode. ``close`` ends the process.
    """

    def __init__(self, path, keep=48):
        ffprobe = shutil.which("ffprobe")
        require(ffprobe and path.is_file(), f"Editing needs FFmpeg on PATH and the master {path}.")
        # fmt: off
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
             "-of", "csv=p=0", str(path)],
            check=True, capture_output=True, text=True, timeout=60,
        )
        # fmt: on
        self.size = tuple(int(v) for v in probe.stdout.strip().split(","))
        self.path, self.keep, self.process, self.next, self.cache = path, keep, None, 0, OrderedDict()

    def frame(self, index):
        if index not in self.cache:
            if self.process is None or index < self.next:
                self.close()
                # fmt: off
                self.process = subprocess.Popen(
                    [shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-i", str(self.path),
                     "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                    stdout=subprocess.PIPE,
                )
                # fmt: on
                self.next = 0
            length = self.size[0] * self.size[1] * 3
            while self.next <= index:
                data = self.process.stdout.read(length)
                require(len(data) == length, f"The master ends before frame {index}.")
                if index - self.next < self.keep:
                    self.cache[self.next] = Image.frombytes("RGB", self.size, data)
                    while len(self.cache) > self.keep:
                        self.cache.popitem(last=False)
                self.next += 1
        self.cache.move_to_end(index)
        return self.cache[index]

    def close(self):
        if self.process:
            self.process.stdout.close()
            self.process.kill()
            self.process.wait(timeout=30)
            self.process = None


def paced(durations, events, pace):
    """Apply a cut's ``pace`` to the frame durations in place; return the dropped frame ranges.

    ``drop`` leaves out the frames from one caption to another, ``after`` holds the last frame of
    each named callout, ``hold`` stretches a named callout to at least that long, and
    ``caption`` holds every kept caption for its minimum reading time.
    """
    frame_of = {e["caption"]: e["frame"] for e in events if "caption" in e}
    dropped = []
    for a, b in pace.get("drop", ()):
        require(a in frame_of and b in frame_of, f"The take has no caption {a!r} or {b!r} to drop between.")
        dropped.append((frame_of[a], frame_of[b]))
        for i in range(frame_of[a], frame_of[b]):
            durations[i] = 0.0

    def last_shown(end):
        return max(i for i in range(end) if durations[i] > 0) if any(durations[:end]) else 0

    for e in events:
        if "callout" in e and e["end"] > e["start"]:
            if e["callout"] in pace.get("after", {}):
                durations[last_shown(e["end"])] += pace["after"][e["callout"]]
            if e["callout"] in pace.get("hold", {}):
                short = pace["hold"][e["callout"]] - sum(durations[e["start"] : e["end"]])
                durations[last_shown(e["end"])] += max(0.0, short)
    if "caption" in pace:
        least, per_word = pace["caption"]
        kept = sorted(
            (e["frame"], e["caption"])
            for e in events
            if "caption" in e and not any(a <= e["frame"] < b for a, b in dropped)
        )
        # A caption reads until the next caption or scene mark, whichever comes first.
        bounds = sorted({f for f, _ in kept} | {e["frame"] for e in events if "mark" in e} | {len(durations)})
        for frame, text in kept:
            following = next(f for f in bounds if f > frame)
            short = least + per_word * len(text.split()) - sum(durations[frame:following])
            durations[last_shown(following)] += max(0.0, short)
    return dropped


class Take:
    """The fitted frames and journaled events of one take, indexed by on-screen time.

    With ``scenes``, a run of consecutive scene marks, time 0 is the first scene's mark and
    ``length`` ends at the next scene's mark or the take's end; chapters outside are dropped,
    so their numbers restart at 1.
    """

    def __init__(self, folder, scenes=None, pace=None):
        self.folder, pace = folder, pace or {}
        durations, events = fitted(folder, pace.get("fit"))
        dropped = paced(durations, events, pace)
        events = [e for e in events if e.get("callout") not in pace.get("skip", ())]
        self.starts, total = [], 0.0
        for d in durations:
            self.starts.append(total)
            total += d
        self.total = self.length = total
        self.shown = [i for i, d in enumerate(durations) if d > 0]
        self.shown_starts = [self.starts[i] for i in self.shown]
        self.offset = 0.0
        chapters = [(self.time(e["frame"]), e["mark"]) for e in events if "mark" in e]
        if scenes:
            names = [name for _, name in chapters]
            missing = [name for name in scenes if name not in names]
            require(not missing, f"The take has no scene {missing}; its scenes are {names}.")
            first, end = names.index(scenes[0]), names.index(scenes[0]) + len(scenes)
            require(names[first:end] == list(scenes), f"Scenes must be consecutive in take order: {names}.")
            self.offset = chapters[first][0]
            self.length = (chapters[end][0] if end < len(chapters) else total) - self.offset
            chapters = chapters[first:end]
        self.chapters = [(t - self.offset, name) for t, name in chapters]

        def at(frame):
            return self.time(frame) - self.offset

        if pace.get("beats"):
            # Chapters named for the story's beats, each starting at a journaled mark or caption.
            first = {}
            for e in events:
                for kind in ("mark", "caption"):
                    if kind in e and 0 <= at(e["frame"]) < self.length:
                        first.setdefault((kind, e[kind]), at(e["frame"]))
            missing = [b for b in pace["beats"] if (b[1], b[2]) not in first]
            require(not missing, f"The cut has no event for the beats {missing}.")
            self.chapters = [(first[(kind, name)], label) for label, kind, name in pace["beats"]]

        # A cut starts without a caption until its own first one; earlier ones belong to the scene before.
        self.captions = [
            (at(e["frame"]), e["caption"])
            for e in events
            if "caption" in e and at(e["frame"]) >= 0 and not any(a <= e["frame"] < b for a, b in dropped)
        ]
        for _, text in self.captions:
            require(len(text.split()) <= 9, f"Caption is longer than nine words: {text}")
        callouts = [dict(e, t0=at(e["start"]), t1=at(e["end"])) for e in events if "callout" in e]
        self.callouts = [c for c in callouts if 0 <= c["t0"] < self.length]
        self.waits = [(at(e["fast"][0]), at(e["fast"][1]), e["label"]) for e in events if e.get("label")]
        self.rects = [(at(e["frame"]), e["rects"]) for e in events if "rects" in e]
        # A retry leaves out frames; fade across the join instead of cutting.
        self.joins = [at(e["cut"][1]) for e in events if "cut" in e] + [at(b) for _, b in dropped]
        self.moves = [(at(e["frame"]), e["move"]) for e in events if "move" in e]
        # Each journaled move ends in a click on its target once the glide lands.
        self.clicks = [(t + GLIDE, move[2:]) for t, move in self.moves]
        nodes = [(at(e["frame"]), e) for e in events if "nodes" in e]
        nodes = [(t, e) for t, e in nodes if 0 <= t < self.length]
        self.pops = [(t, e["nodes"]) for t, e in nodes if e.get("kind") != "map"]
        self.walks = [(t, e["nodes"]) for t, e in nodes if e.get("kind") == "map"]
        self.master = Master(folder / MASTER)

    def time(self, frame):
        """The take's own start time of ``frame``, before any scene offset."""
        return self.starts[frame] if frame < len(self.starts) else self.total

    def image(self, t):
        return self.master.frame(self.shown[max(0, bisect.bisect_right(self.shown_starts, t + self.offset) - 1)])

    @staticmethod
    def last(items, t):
        found = [item for item in items if item[0] <= t]
        return found[-1] if found else None

    def state(self, t):
        """Chapter, caption, callout and wait shown at body time ``t``."""
        chapter = self.last(self.chapters, t)
        return {
            "chapter": chapter and (self.chapters.index(chapter) + 1, chapter[1], chapter[0]),
            "caption": self.last(self.captions, t),
            "callout": next((c for c in self.callouts if c["t0"] <= t < c["t1"]), None),
            "wait": next((w for w in self.waits if w[0] <= t < w[1]), None),
            "join": next((j for j in self.joins if j <= t < j + FADE), None),
        }


def target(callout):
    """The union of the callout's start and end rects, clamped to the frame."""
    a, b = callout["box"], callout["box_end"]
    x0, y0 = min(a["x"], b["x"]), min(a["y"], b["y"])
    x1 = max(a["x"] + a["width"], b["x"] + b["width"])
    y1 = max(a["y"] + a["height"], b["y"] + b["height"])
    return max(0.0, x0), max(0.0, y0), min(float(W), x1), min(float(H), y1)


def view(callout, strength):
    """Crop origin and scale for an eased zoom on the callout; ``strength`` 0..1."""
    x0, y0, x1, y1 = target(callout)
    pad = 28
    zoom = min(callout["zoom"], W / (x1 - x0 + 2 * pad), H / (y1 - y0 + 2 * pad))
    zoom = 1 + (max(zoom, 1.0) - 1) * strength
    width, height = W / zoom, H / zoom
    cx = min(max((x0 + x1) / 2, width / 2), W - width / 2)
    cy = min(max((y0 + y1) / 2, height / 2), H - height / 2)
    return cx - width / 2, cy - height / 2, zoom


def strength(callout, t, ramp):
    return ease((t - callout["t0"]) / ramp) * ease((callout["t1"] - t) / ramp)


def wipe(old, new, progress):
    """``new`` revealed over ``old`` from the left, with a violet leading edge."""
    x = round(W * ease_out(progress))
    frame = old.copy()
    frame.paste(new.crop((0, 0, x, H)), (0, 0))
    if 0 < x < W:
        ImageDraw.Draw(frame).rectangle((x - 2, 0, x + 1, H), fill=VIOLET)
    return frame


def overlaps(a, b):
    return bool(a and b) and not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


class Editor:
    def __init__(self, take, fonts, spec):
        self.take, self.fonts, self.spec = take, fonts, spec
        self.hold, self.lapse, self.wipe = spec.get("opener", (HOLD, LAPSE, WIPE))
        self.intro = self.hold + self.lapse + self.wipe
        self.effects = spec.get("effects", EFFECTS)
        name, nth = spec["poster"]
        if name == "end":
            self.poster_t = take.length - 1e-3
        else:
            found = [c for c in take.callouts if c["callout"] == name and c["t1"] > c["t0"]]
            require(len(found) > nth, f"The cut has no {name} callout #{nth + 1} for its poster.")
            self.poster_t = (found[nth]["t0"] + found[nth]["t1"]) / 2
        # The opener alternates between these two, so keep them rather than decode them again.
        self.poster = take.image(self.poster_t).copy()
        self.first = take.image(0.0).copy()
        self.befores, self.insets = {}, {}

    def before(self, at):
        """The picture shown just before body time ``at``; first asked for right after it."""
        if at not in self.befores:
            self.befores[at] = self.take.image(at - 1e-3).copy()
        return self.befores[at]

    def opener(self, u):
        """The poster frame under the headline, a time-lapse up to it, then a wipe into the take;
        without a time-lapse and a wipe the opener cuts to the take."""
        if u < self.hold:
            source = self.poster_t
        else:
            source = self.poster_t * ease((u - self.hold) / self.lapse)
        frame = self.poster if source == self.poster_t else self.take.image(source).copy()
        if u >= self.intro - self.wipe:
            frame = wipe(frame, self.first, (u - self.intro + self.wipe) / self.wipe)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        box = self.headline(layer, u)
        frame = frame.copy()
        frame.paste(layer, (0, 0), layer)
        return frame, {"t": round(u, 3), "card": "opener", "source_t": round(source, 3), "headline_box": box}

    def headline(self, layer, u):
        """A solid band with the cut's headline; the phrase for the time-lapse's progress is lit."""
        lift = BAND * ease_out((u - self.intro + self.wipe) / self.wipe) if u > self.intro - self.wipe else 0.0
        draw = ImageDraw.Draw(layer)
        top = -lift
        draw.rectangle((0, top, W, top + BAND), fill=(*INK, 255))
        kicker, font = self.fonts.get(20, 650), self.fonts.get(50, 800)
        draw.text((48, top + 22), TITLE, font=kicker, fill=(*ACCENT, 255))
        phrases = self.spec["headline"]
        lapse = (u - self.hold) / self.lapse if self.lapse else -1
        lit = min(len(phrases) - 1, int(lapse * len(phrases))) if 0 <= lapse < 1 else None
        x = 48
        for i, phrase in enumerate(phrases):
            left, _, right, _ = draw.textbbox((0, 0), phrase, font=font)
            draw.text((x - left, top + 52), phrase, font=font, fill=(*(ACCENT if i == lit else (255, 255, 255)), 255))
            x += right - left + 18
        return [0, round(top), W, round(top + BAND)]

    def outro(self, t):
        """A solid card over the dimmed last frame of the take."""
        frame = Image.alpha_composite(
            self.before(self.take.length).convert("RGBA"), Image.new("RGBA", (W, H), (*INK, 150))
        )
        e = ease_out(t / 0.5)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        rise = 24 * (1 - e)
        card = (W / 2 - 400, H / 2 - 150 + rise, W / 2 + 400, H / 2 + 150 + rise)
        draw.rounded_rectangle(card, 20, fill=(*PAPER, round(255 * e)))
        f = self.fonts
        lines = [
            (card[1] + 48, OUTRO_LINES[0], f.get(34, 700), INK, 0.15, False),
            (card[1] + 132, OUTRO_LINES[1], f.get(30, 500, mono=True), (255, 255, 255), 0.35, True),
            (card[1] + 218, OUTRO_LINES[2], f.get(32, 700), VIOLET, 0.55, False),
        ]
        for y, text, font, color, start, boxed in lines:
            a = round(255 * ease_out((t - start) / 0.4))
            left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
            x = (W - (right - left)) / 2
            if boxed:
                draw.rounded_rectangle(
                    (x - 24, y - 14, x + right - left + 24, y + bottom - top + 14), 12, fill=(*INK, a)
                )
            draw.text((x - left, y - top), text, font=font, fill=(*color, a))
        frame.alpha_composite(layer)
        return frame.convert("RGB")

    def body(self, t):
        """One edited body frame and the annotation state drawn on it."""
        take, state = self.take, self.take.state(t)
        frame = take.image(t).copy()
        if state["join"] is not None:
            frame = Image.blend(self.before(state["join"]), take.image(t), ease((t - state["join"]) / FADE))
        info = {"t": round(t, 3), "chapter": state["chapter"] and state["chapter"][1]}
        chapter = state["chapter"]
        if "wipe" in self.effects and chapter and chapter[0] > 1 and t - chapter[2] < WIPE:
            frame = wipe(self.before(chapter[2]), frame, (t - chapter[2]) / WIPE)
            info["wipe"] = round((t - chapter[2]) / WIPE, 3)
        callout = state["callout"]
        offset, zoom, ring = (0.0, 0.0), 1.0, None
        if callout:
            s = strength(callout, t, 0.35)
            x0, y0, zoom = view(callout, strength(callout, t, 0.6) if callout["zoom"] > 1 else 0.0)
            if zoom > 1.001:
                frame = frame.resize((W, H), Image.LANCZOS, box=(x0, y0, x0 + W / zoom, y0 + H / zoom))
            offset = (x0, y0)
            bx0, by0, bx1, by1 = target(callout)
            pad = 6 + 8 * (1 - s)
            ring = (
                (bx0 - x0) * zoom - pad,
                (by0 - y0) * zoom - pad,
                (bx1 - x0) * zoom + pad,
                (by1 - y0) * zoom + pad,
            )
            overlay = Image.new("RGBA", (W, H), (0, 0, 0, round(255 * 0.35 * s)))
            draw = ImageDraw.Draw(overlay)
            draw.rounded_rectangle(ring, 12, fill=(0, 0, 0, 0))
            draw.rounded_rectangle(
                (ring[0] - 4, ring[1] - 4, ring[2] + 4, ring[3] + 4), 15, outline=(*ACCENT, round(110 * s)), width=5
            )
            draw.rounded_rectangle(ring, 12, outline=(*VIOLET, round(255 * s)), width=3)
            frame = Image.alpha_composite(frame.convert("RGBA"), overlay).convert("RGB")
            info.update(callout=callout["callout"], ring=[round(v) for v in ring], zoom=round(zoom, 3))
            if callout.get("text") and "count" in self.effects:
                info["count_box"], info["count"] = self.count_up(frame, callout, t, ring)
        frame = frame.convert("RGBA")
        if "pops" in self.effects:
            self.highlight(frame, t, offset, zoom, info, "pops", self.take.pops, 0.08, 0.6)
        if "walk" in self.effects:
            self.walk(frame, t, offset, zoom, info)
        info["pip"] = self.inset(frame, t) if "inset" in self.effects else None
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        self.cursor(layer, t, offset, zoom)
        if "progress" in self.effects:
            self.progress(layer, t)
        if state["chapter"]:
            number, title, start = state["chapter"]
            e = ease_out((t - start) / 0.45)
            info["chapter_box"] = pill(
                layer,
                (round(20 - 16 * (1 - e)), 18),
                f"{number} · {title}",
                self.fonts.get(21, 650),
                fill=(255, 255, 255),
                color=INK,
                alpha=e,
                pad=(16, 9),
                radius=20,
                bar=VIOLET,
            )
        caption_top = H - 26
        if state["caption"]:
            start, text = state["caption"]
            box = self.caption(layer, text, self.fonts.get(28, 600), t - start)
            caption_top = box[1]
            info.update(caption=text, caption_box=box)
        if state["wait"]:
            start, _, label = state["wait"]
            self.thinking(layer, label, t - start, caption_top - 12)
            info["wait"] = label
        frame.alpha_composite(layer)
        return frame.convert("RGB"), info

    def progress(self, layer, t):
        """A segment per chapter across the top edge, filled up to ``t``."""
        draw = ImageDraw.Draw(layer)
        starts = [c[0] for c in self.take.chapters] + [self.take.length]
        for a, b in zip(starts, starts[1:]):
            x0, x1 = W * a / self.take.length + 2, W * b / self.take.length - 2
            draw.rectangle((x0, 0, x1, 4), fill=(*INK, 50))
            fill = min(1.0, max(0.0, (t - a) / (b - a)))
            if fill:
                draw.rectangle((x0, 0, x0 + (x1 - x0) * fill, 4), fill=(*VIOLET, 255))

    def inset(self, frame, t):
        """After a request is sent, show it as an inset over the canvas until the next callout."""
        sent = [c for c in self.take.callouts if c["callout"] == "prompt" and c["t1"] <= t]
        if not sent:
            return None
        c = sent[-1]
        later = [d["t0"] for d in self.take.callouts if d["t0"] >= c["t1"]]
        chapter_end = next((a for a, _ in self.take.chapters if a > c["t1"]), self.take.length)
        until = min([c["t1"] + PIP_MAX, chapter_end, *later])
        if t >= until:
            return None
        key = c["t1"]
        if key not in self.insets:
            box = c["box_end"]
            crop = self.before(c["t1"]).crop(
                (round(box["x"]), round(box["y"]), round(box["x"] + box["width"]), round(box["y"] + box["height"]))
            )
            self.insets[key] = crop.resize((round(crop.width * 1.25), round(crop.height * 1.25)), Image.LANCZOS)
        image = self.insets[key]
        e = ease_out((t - c["t1"]) / 0.35) * ease_out((until - t) / 0.3)
        label = self.fonts.get(15, 650)
        x, y = 20 - 24 * (1 - e), 70
        card = (x, y, x + image.width + 24, y + image.height + 44)
        a = round(255 * e)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.rounded_rectangle(card, 12, fill=(255, 255, 255, a), outline=(*VIOLET, a), width=2)
        d.text((x + 12, y + 10), "Your request", font=label, fill=(*MUTED, a))
        shown = image.convert("RGBA")
        shown.putalpha(a)
        layer.alpha_composite(shown, (round(x + 12), y + 32))
        frame.alpha_composite(layer)
        return [round(v) for v in card]

    def count_up(self, frame, callout, t, ring):
        """Restate the journaled usage text above the ring, its figures counting up from zero;
        return the pill's box and the text shown."""
        e = ease_out((t - callout["t0"]) / 0.8)

        def counted(match):
            text = match.group()
            decimals = len(text.split(".")[1]) if "." in text else 0
            value = float(text.replace(",", "")) * e
            return f"{value:,.{decimals}f}" if "," in text else f"{value:.{decimals}f}"

        text = re.sub(r"\d[\d,]*(?:\.\d+)?", counted, " ".join(callout["text"].split()))
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        font = self.fonts.get(22, 650)
        left, top, right, bottom = ImageDraw.Draw(layer).textbbox((0, 0), text, font=font)
        x = min(max(8, ring[0]), W - (right - left) - 48)
        y = max(64, ring[1] - (bottom - top) - 34)
        s = strength(callout, t, 0.35)
        box = pill(layer, (round(x), round(y)), text, font, fill=INK, color=(255, 255, 255), alpha=s, bar=ACCENT)
        frame.paste(layer, (0, 0), layer)
        return [round(v) for v in box], text

    def walk(self, frame, t, offset, zoom, info):
        """Walk a highlight through a proposal's journaled map nodes in order, one at a time,
        across the callout that holds the map: the first one still on screen when the nodes were
        journaled, which is usually the one that starts right after."""
        for at, rects in self.take.walks:
            callout = next((c for c in self.take.callouts if c["t1"] > at), None)
            if callout and rects:
                begin = max(at, callout["t0"])
                step = max(0.3, (callout["t1"] - begin - 0.6) / len(rects))
                self.highlight(frame, t, offset, zoom, info, "walk", [(begin + 0.3, rects)], step, step)

    def highlight(self, frame, t, offset, zoom, info, key, groups, stagger, life):
        """Ring each journaled rect of ``groups`` in turn, ``stagger`` s apart for ``life`` s,
        each ring settling as it fades; journal the drawn rings under ``key``."""
        for at, rects in groups:
            for i, r in enumerate(rects):
                age = t - at - i * stagger
                if not 0 <= age < life:
                    continue
                grow = 6 * (1 - ease_out(age / 0.3))
                a = round(255 * min(1.0, age / 0.15) * (1 - max(0.0, (age - life + 0.25) / 0.25)))
                box = [
                    (r["x"] - offset[0]) * zoom - 6 - grow,
                    (r["y"] - offset[1]) * zoom - 6 - grow,
                    (r["x"] + r["width"] - offset[0]) * zoom + 6 + grow,
                    (r["y"] + r["height"] - offset[1]) * zoom + 6 + grow,
                ]
                layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                ImageDraw.Draw(layer).rounded_rectangle(box, 12, outline=(*VIOLET, a), width=3)
                frame.alpha_composite(layer)
                info.setdefault(key, []).append([round(v) for v in box])

    def cursor(self, layer, t, offset, zoom):
        """The pointer glides between the journaled click targets, as the page cursor did, and
        presses with a ripple when it lands."""
        move = self.take.last(self.take.moves, t)
        if move:
            e = ease((t - move[0]) / GLIDE)
            x0, y0, x1, y1 = move[1]
            x, y = x0 + (x1 - x0) * e, y0 + (y1 - y0) * e
        else:
            x, y = 110, 160
        x, y = (x - offset[0]) * zoom, (y - offset[1]) * zoom
        draw = ImageDraw.Draw(layer)
        press = 1.0
        for at, (cx, cy) in self.take.clicks:
            age = t - at
            if 0 <= age < RIPPLE and "ripple" in self.effects:
                e = ease_out(age / RIPPLE)
                rx, ry, r = (cx - offset[0]) * zoom, (cy - offset[1]) * zoom, 10 + 24 * e
                draw.ellipse((rx - r, ry - r, rx + r, ry + r), outline=(*VIOLET, round(170 * (1 - e))), width=3)
                press = 1 - 0.2 * math.sin(math.pi * min(1.0, age / 0.2))
        draw.ellipse((x - 14, y - 14, x + 14, y + 14), fill=(*VIOLET, 66))
        r = 10 * press
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, 255))
        r = 8 * press
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(*VIOLET, 255))

    def caption(self, layer, text, font, elapsed):
        """The caption pill slides in and reveals its words one by one."""
        draw = ImageDraw.Draw(layer)
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
        height = bottom - top + 28
        e = ease_out(elapsed / 0.3)
        x, y = 24 - 28 * (1 - e), H - 26 - height
        box = (x, y, x + right - left + 48, y + height)
        a = round(255 * e)
        draw.rounded_rectangle(box, 12, fill=(*INK, round(0.95 * a)))
        draw.rounded_rectangle((x, y, x + 5, y + height), 2, fill=(*ACCENT, a))
        cursor = x + 28 - left
        for i, word in enumerate(text.split(" ")):
            w = ease_out((elapsed - 0.08 - i * 0.05) / 0.25)
            draw.text((cursor, y + 14 - top + 8 * (1 - w)), word, font=font, fill=(255, 255, 255, round(a * w)))
            cursor += draw.textlength(word + " ", font=font)
        return [round(v) for v in box]

    def thinking(self, layer, label, elapsed, bottom):
        font = self.fonts.get(20, 600)
        draw = ImageDraw.Draw(layer)
        left, top, right, low = draw.textbbox((0, 0), label, font=font)
        height = low - top + 18
        x, y = 24, bottom - height
        draw.rounded_rectangle(
            (x, y, x + right - left + 80, y + height),
            height / 2,
            fill=(255, 255, 255, 245),
            outline=(*ACCENT, 255),
            width=2,
        )
        draw.text((x + 16 - left, y + 9 - top), label, font=font, fill=(*INK, 255))
        for i in range(3):
            phase = (elapsed * 2.2 - i * 0.18) % 1.0
            pulse = ease(phase * 2) * ease((1 - phase) * 2)
            cx, cy, r = x + right - left + 30 + i * 14, y + height / 2, 3 + 1.5 * pulse
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*VIOLET, round(110 + 145 * pulse)))


def frames(editor):
    """Yield (time, image, info) for the whole cut at FPS; frame 0 is the poster."""
    length = editor.take.length
    intro = editor.intro
    for k in range(round((intro + length + OUTRO) * FPS)):
        t = k / FPS
        if t < intro:
            image, info = editor.opener(t)
            yield t, image, info
        elif t < intro + length:
            image, info = editor.body(t - intro)
            yield t, image, {**info, "t": round(t, 3)}
        else:
            u = t - intro - length
            image = editor.outro(u)
            if u < 0.5:
                image = Image.blend(editor.body(length - 1e-3)[0], image, ease(u / 0.5))
            yield t, image, {"t": round(t, 3), "card": "outro"}


def sample_times(editor):
    """Times of the review frames: the opener's time-lapse, a chapter wipe, the request inset,
    a callout, both usage zooms, diagnose and the outro. The poster is frame 0."""

    def mid(name):
        c = next((c for c in take.callouts if c["callout"] == name and c["t1"] > c["t0"]), None)
        return c and intro + (c["t0"] + c["t1"]) / 2

    take, intro, effects = editor.take, editor.intro, editor.effects
    prompt = next((c for c in take.callouts if c["callout"] == "prompt"), None)
    pops = take.pops and intro + take.pops[0][0] + 0.3
    return {
        "time-lapse": editor.lapse and editor.hold + editor.lapse / 2,
        "chapter wipe": "wipe" in effects and len(take.chapters) > 1 and intro + take.chapters[1][0] + WIPE / 2,
        "request": prompt and intro + prompt["t1"] + 1.0,
        "flow map": mid("flow map"),
        "nodes pop in": "pops" in effects and pops,
        "callout": mid("proposal"),
        "usage zoom": mid("usage line"),
        "conversation total": mid("conversation total"),
        "diagnose": mid("diagnosis"),
        "outro": intro + take.length + OUTRO - 0.4,
    }


def render(raw, out, font=None, cut=None):
    """Write the full cut, the landing MP4/WebM, the README GIF (unless ``cut`` has none) and the
    poster into ``out``, with the parameters and scripts that made them. ``cut`` names an entry of
    CUTS. ``out`` must be new: edits never overwrite."""
    ffmpeg = shutil.which("ffmpeg")
    require(ffmpeg, "Editing requires FFmpeg on PATH.")
    require(cut is None or cut in CUTS, f"Unknown cut {cut}; use one of {sorted(CUTS)}.")
    require(not out.exists() or not any(out.iterdir()), f"{out} is not empty; write a new edit version.")
    spec = CUTS[cut] if cut else {**CUTS["build"], "scenes": None}
    take = Take(raw, spec["scenes"], spec.get("pace"))
    require(take.master.size == (W, H), f"The master is {take.master.size}, not {W}x{H}.")
    fonts = Fonts(font)
    editor = Editor(take, fonts, spec)
    samples = {k: v for k, v in sample_times(editor).items() if v}
    wanted = {round(v * FPS): k for k, v in samples.items()}
    (out / "samples").mkdir(parents=True)
    scripts = out / "edit-script"
    scripts.mkdir()
    for name in ("showcase_edit.py", "smooth_recording.py", "walkthrough_checks.py"):
        shutil.copy2(Path(__file__).with_name(name), scripts / name)
    params = {
        "raw": str(raw.resolve()),
        "font": fonts.path,
        "mono_font": fonts.mono,
        "size": [W, H],
        "fps": FPS,
        "opener_s": editor.intro,
        "poster_take_s": round(editor.poster_t + take.offset, 3),
        "outro_s": OUTRO,
        "fade_s": FADE,
        "full_crf": FULL_CRF,
        "landing_crf": LANDING_CRF,
        "webm_crf": WEBM_CRF,
        "cut": cut and {"name": cut, **spec},
        "gif": GIF if spec["gif"] else None,
        "command": " ".join(
            ["python showcase_edit.py edit", str(raw), "<new folder>", font or "", f"--cut {cut}" if cut else ""]
        ).strip(),
    }
    (out / "edit-params.json").write_text(json.dumps(params, indent=2, default=sorted) + "\n")
    full = out / "showcase-full.mp4"
    # fmt: off
    encoder = subprocess.Popen(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow",
         "-crf", str(FULL_CRF), "-tune", "animation", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
         "-an", str(full)],
        stdin=subprocess.PIPE,
    )
    # fmt: on
    log = (out / "edit.jsonl").open("w")
    try:
        for k, (_, image, info) in enumerate(frames(editor)):
            encoder.stdin.write(image.tobytes())
            log.write(json.dumps(info) + "\n")
            if k in wanted:
                image.save(out / "samples" / f"{wanted[k].replace(' ', '-')}.png")
            if k == 0:
                image.save(out / "showcase-poster.jpg", quality=86, optimize=True, progressive=True)
    finally:
        take.master.close()
        encoder.stdin.close()
        log.close()
        require(encoder.wait(timeout=900) == 0, "FFmpeg failed to encode the full cut.")
    until = next((t for t, name in take.chapters if name == GIF["until"]), take.length)
    derive(ffmpeg, full, out, spec["gif"] and editor.intro + until, editor.intro + take.length + OUTRO)
    for name, limit in BUDGET.items():
        path = out / name
        require(not path.exists() or path.stat().st_size <= limit, f"{name} exceeds {limit} bytes.")
    return editor


def derive(ffmpeg, full, out, gif_end, total):
    """The landing MP4 and WebM, and unless ``gif_end`` is falsy the README GIF: the full cut up
    to ``gif_end`` seconds, then a crossfade into the outro."""

    def run(*args):
        subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(full), *args], check=True, timeout=900
        )

    # fmt: off
    run("-c:v", "libx264", "-preset", "slow", "-crf", str(LANDING_CRF), "-tune", "animation",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(out / "showcase.mp4"))
    run("-c:v", "libvpx-vp9", "-b:v", "0", "-crf", str(WEBM_CRF), "-row-mt", "1", "-threads", "2", "-an",
        str(out / "showcase.webm"))
    if not gif_end:
        return
    run("-filter_complex",
        f"[0]trim=0:{gif_end:.3f},setpts=PTS-STARTPTS[head];"
        f"[0]trim=start={total - OUTRO:.3f},setpts=PTS-STARTPTS[tail];"
        f"[head][tail]xfade=transition=fade:duration=0.4:offset={gif_end - 0.4:.3f},"
        f"fps={GIF['fps']},scale={GIF['width']}:-2:flags=lanczos,split[a][b];"
        f"[a]palettegen=max_colors={GIF['colors']}:stats_mode=full[p];"
        "[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle",
        "-loop", "0", str(out / "showcase.gif"))
    # fmt: on


def archive(take_dir, raw):
    """Keep the unedited take in ``raw`` once: a near-lossless 4:4:4 master with frame ``i`` of
    the take as video frame ``i`` at MASTER_FPS, the journal with the original timestamps, and
    the marks. Captured timestamps can repeat or step back, so the master's own timing is a
    constant rate rather than the take's. The edit decodes its frames from the master, so the
    PNGs are not kept. Return the master's size in bytes."""
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    require(ffmpeg and ffprobe, "Archiving requires FFmpeg on PATH.")
    require(not raw.exists() or not any(raw.iterdir()), f"{raw} already holds a take; it is never overwritten.")
    raw.mkdir(parents=True, exist_ok=True)
    frames_dir = take_dir / "frames"
    stamps = [float(t) for t in (frames_dir / "timestamps.txt").read_text().split()]
    master = raw / MASTER
    # fmt: off
    subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(MASTER_FPS), "-start_number", "0",
         "-i", str(frames_dir / "frame%05d.png"), "-frames:v", str(len(stamps)), "-c:v", "libx264",
         "-preset", "slow", "-crf", str(MASTER_CRF), "-pix_fmt", "yuv444p", "-movflags", "+faststart", "-an",
         str(master)],
        check=True,
        timeout=1800,
    )
    count = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
         "stream=nb_read_packets", "-of", "csv=p=0", str(master)],
        check=True, capture_output=True, text=True, timeout=600,
    ).stdout.strip()
    # fmt: on
    require(count == str(len(stamps)), f"The master holds {count} frames, not the {len(stamps)} captured.")
    for name in ("events.jsonl", "timestamps.txt", "timeline.txt"):
        shutil.copy2(frames_dir / name, raw / name)
    events = [json.loads(line) for line in (frames_dir / "events.jsonl").read_text().splitlines()]
    with (raw / "rects.jsonl").open("w") as rects:
        for e in events:
            if "rects" in e or "callout" in e:
                rects.write(json.dumps(e) + "\n")
    durations, _ = fitted(frames_dir)
    marks = [
        {
            "scene": e["mark"],
            "frame": e["frame"],
            "original_s": round(stamps[min(e["frame"], len(stamps) - 1)] - stamps[0], 3),
            "fitted_s": round(sum(durations[: e["frame"]]), 3),
        }
        for e in events
        if "mark" in e
    ]
    (raw / "marks.json").write_text(json.dumps(marks, indent=2) + "\n")
    return master.stat().st_size


def report(editor, out, count=14):
    """Print the annotation state of ``take``'s edit in ``out`` at ``count`` evenly spaced times
    and every callout midpoint; check each ring lies inside the frame and on its journaled rect,
    and that the request inset covers no highlight or caption."""
    take, intro = editor.take, editor.intro
    infos = [json.loads(line) for line in (out / "edit.jsonl").read_text().splitlines()]
    picks = {round(i * (len(infos) - 1) / (count - 1)) for i in range(count)}
    picks |= {round((intro + (c["t0"] + c["t1"]) / 2) * FPS) for c in take.callouts if c["t1"] > c["t0"]}
    problems = []
    for k in sorted(p for p in picks if p < len(infos)):
        info = infos[k]
        line = {key: info.get(key) for key in ("t", "card", "chapter", "caption", "callout", "ring", "zoom", "wait")}
        if info.get("callout"):
            body = info["t"] - intro
            callout = next(c for c in take.callouts if c["callout"] == info["callout"] and c["t0"] <= body < c["t1"])
            x0, y0, x1, y1 = target(callout)
            ring, zoom = info["ring"], info["zoom"]
            inside = 0 <= ring[0] and 0 <= ring[1] and ring[2] <= W and ring[3] <= H
            drift = max(abs(callout["box"][key] - callout["box_end"][key]) for key in ("x", "y", "width", "height"))
            # The ring is the journaled rect scaled by the zoom, plus at most 14 px of padding.
            matches = (
                abs((ring[2] - ring[0]) - (x1 - x0) * zoom) <= 30 and abs((ring[3] - ring[1]) - (y1 - y0) * zoom) <= 30
            )
            scene = take.last([r for r in take.rects if callout["callout"] in r[1]], callout["t0"])
            line.update(
                journaled=[round(v) for v in (x0, y0, x1, y1)],
                inside=inside,
                drift=round(drift),
                ring_matches=matches,
                scene_rect=scene and {key: round(v) for key, v in scene[1][callout["callout"]].items()},
            )
            if overlaps(ring, info.get("caption_box")):
                line["overlaps_caption"] = True
            if not inside or not matches:
                problems.append(info["t"])
        print(json.dumps(line))
    # The request inset must leave every highlight and caption readable.
    covered = [i["t"] for i in infos if any(overlaps(i.get("pip"), i.get(key)) for key in ("ring", "caption_box"))]
    print("INSET OVERLAPS", covered[:5] or "none")
    problems += covered
    for c in take.callouts:
        if c["t1"] > c["t0"]:
            print("CALLOUT", c["callout"], f"{intro + c['t0']:.2f}-{intro + c['t1']:.2f}s zoom={c['zoom']}")
    print("PROBLEMS", problems or "none")
    return not problems


if __name__ == "__main__":
    args = sys.argv[1:]
    cut = None
    if "--cut" in args:
        at = args.index("--cut")
        require(at + 1 < len(args), "--cut needs a name.")
        cut = args.pop(at + 1)
        args.pop(at)
    action, source, target_dir = args[0], Path(args[1]), Path(args[2])
    if action == "archive":
        require(cut is None, "--cut applies to edit only.")
        print("MASTER BYTES", archive(source, target_dir))
    else:
        require(action == "edit", "Use archive or edit.")
        editor = render(source, target_dir, args[3] if len(args) > 3 else None, cut)
        require(report(editor, target_dir), "An annotation lies outside the frame or off its element.")
