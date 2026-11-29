"""Scene cuts, the archived master and the journal-driven overlays of the showcase editor, on
a synthetic take.

Needs FFmpeg on PATH: the edit decodes its frames from the master that ``archive`` writes.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import showcase_edit as edit
from PIL import Image
from walkthrough_checks import Failed

# Two cuts over the take's nine scenes, each two one-second frames, with the default effects.
CUTS = {
    "build": {
        "headline": ("Describe a flow.", "Review it.", "Run it."),
        "poster": ("proposal", 1),
        "scenes": (
            "Describe the flow",
            "Review before you apply",
            "Change it in a sentence",
            "See what it cost",
            "Undo any change",
            "Run and check",
        ),
    },
    "diagnose": {
        "headline": ("Ask why it failed.", "Fix it in a sentence."),
        "poster": ("proposal", 0),
        "scenes": ("Ask the guides", "Diagnose a failure", "Repair"),
    },
}
SCENES = [name for cut in ("build", "diagnose") for name in CUTS[cut]["scenes"]]
COUNT = 2 * len(SCENES)


def color(i):
    return (13 * i, 200 - 9 * i, 40)


def box(x, y, width, height):
    return {"x": x, "y": y, "width": width, "height": height}


PROMPT = box(960, 640, 300, 60)
NODES = [box(50, 300, 100, 40), box(200, 320, 100, 40)]
MAP = [box(980, 320, 40, 40), box(1060, 320, 40, 40)]


def write_take(folder, stamps=tuple(float(i) for i in range(COUNT))):
    frames = folder / "frames"
    frames.mkdir(parents=True)
    for i in range(COUNT):
        Image.new("RGB", (edit.W, edit.H), color(i)).save(frames / f"frame{i:05}.png")
    (frames / "timestamps.txt").write_text("\n".join(map(str, stamps)) + "\n")
    events = [{"fit": 1000.0, "max_still": 5.0, "hold": 1.0}]
    events += [{"mark": name, "frame": 2 * i} for i, name in enumerate(SCENES)]
    panel = box(960, 300, 300, 200)
    events += [
        # Build: a request, two proposals (the second is the poster), a click, new nodes, usage.
        {"callout": "prompt", "start": 1, "end": 2, "zoom": 1.0, "box": PROMPT, "box_end": PROMPT},
        {"callout": "proposal", "start": 3, "end": 4, "zoom": 1.0, "box": panel, "box_end": panel},
        {"move": [110, 160, 300, 220], "frame": 4},
        {"nodes": NODES, "frame": 5},
        # The map's nodes, journaled just before the callout that holds the map.
        {"nodes": MAP, "kind": "map", "frame": 7},
        {"callout": "proposal", "start": 6, "end": 7, "zoom": 1.0, "box": panel, "box_end": panel},
        {
            "callout": "usage line",
            "start": 8,
            "end": 10,
            "zoom": 1.0,
            "box": panel,
            "box_end": panel,
            "text": "1,234 tokens  $0.0012",
        },
        # Diagnose: the repair proposal is its poster.
        {"callout": "proposal", "start": 14, "end": 15, "zoom": 1.0, "box": panel, "box_end": panel},
        # The last build caption, then the first diagnose caption one frame after its mark.
        {"caption": "Build ends", "frame": 11},
        {"caption": "Diagnose starts", "frame": 13},
    ]
    (frames / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
    (frames / "timeline.txt").write_text("file frame00000.png\n")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is not on PATH.")
class ArchivedTakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        root = Path(cls.dir.name)
        write_take(root / "take")
        cls.raw = root / "raw"
        cls.master_bytes = edit.archive(root / "take", cls.raw)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def take(self, scenes=None):
        take = edit.Take(self.raw, scenes)
        self.addCleanup(take.master.close)
        return take

    def assertShows(self, take, t, frame):
        pixel = take.image(t).getpixel((16, 16))
        self.assertTrue(all(abs(a - b) <= 4 for a, b in zip(pixel, color(frame))), (t, pixel, color(frame)))

    def test_archive_keeps_the_master_and_journal_but_no_frames(self):
        names = {p.name for p in self.raw.iterdir()}
        self.assertEqual(
            names, {"raw-master.mp4", "events.jsonl", "timestamps.txt", "timeline.txt", "rects.jsonl", "marks.json"}
        )
        self.assertEqual(self.master_bytes, (self.raw / "raw-master.mp4").stat().st_size)
        marks = json.loads((self.raw / "marks.json").read_text())
        self.assertEqual([(m["scene"], m["original_s"]) for m in marks][-1], ("Repair", 16.0))

    def test_frames_decode_from_the_master_in_any_order(self):
        take = self.take()
        self.assertEqual((take.length, len(take.chapters), len(take.callouts)), (18.0, len(SCENES), 5))
        for t in (12.0, 3.5, 17.9, 0.0):
            self.assertShows(take, t, int(t))
        master = edit.Master(self.raw / edit.MASTER, keep=1)
        self.addCleanup(master.close)
        for i in (15, 2):  # A frame that left the cache restarts the decode.
            pixel = master.frame(i).getpixel((16, 16))
            self.assertTrue(all(abs(a - b) <= 4 for a, b in zip(pixel, color(i))), (i, pixel))

    def test_each_cut_starts_at_its_first_mark_and_ends_at_the_next(self):
        build = self.take(CUTS["build"]["scenes"])
        diagnose = self.take(CUTS["diagnose"]["scenes"])
        self.assertEqual([t for t, _ in build.chapters], [0.0, 2.0, 4.0, 6.0, 8.0, 10.0])
        self.assertEqual(build.length, 12.0)
        self.assertEqual(diagnose.chapters, [(0.0, "Ask the guides"), (2.0, "Diagnose a failure"), (4.0, "Repair")])
        self.assertEqual(diagnose.length, 6.0)  # Five frames of one second and the one-second hold.
        self.assertShows(diagnose, 0.0, 12)
        self.assertShows(diagnose, diagnose.length - 1e-3, 17)
        self.assertEqual([c["callout"] for c in build.callouts], ["prompt", "proposal", "proposal", "usage line"])
        self.assertEqual([(c["callout"], c["t0"]) for c in diagnose.callouts], [("proposal", 2.0)])
        # The build's journaled nodes stay in the build cut.
        self.assertEqual((len(build.walks), len(build.pops)), (1, 1))
        self.assertEqual((diagnose.walks, diagnose.pops), ([], []))
        self.assertIsNone(diagnose.state(0.5)["caption"], "A cut shows no caption of the scene before it.")
        self.assertEqual(diagnose.state(1.0)["caption"], (1.0, "Diagnose starts"))
        self.assertEqual(build.state(11.5)["caption"], (11.0, "Build ends"))

    def test_unknown_or_scattered_scenes_are_refused(self):
        for scenes in (["Ask the guides", "Repair"], ["Repair", "Ask the guides"], ["No such scene"]):
            with self.subTest(scenes=scenes), self.assertRaises(Failed):
                self.take(scenes)

    def test_frames_painted_in_a_burst_keep_their_index(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        # A burst of 60 fps paints, as Chromium delivers them while the panel animates.
        write_take(root / "take", [i / 60 for i in range(COUNT // 2)] + [i + 1.0 for i in range(COUNT // 2)])
        edit.archive(root / "take", root / "raw")
        # fmt: off
        pts = subprocess.run(
            [shutil.which("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts",
             "-of", "csv=p=0", str(root / "raw" / edit.MASTER)],
            check=True, capture_output=True, text=True, timeout=60,
        ).stdout.split()
        # fmt: on
        self.assertEqual(len(set(pts)), COUNT, "Equal timestamps let the decoder reorder frames.")
        master = edit.Master(root / "raw" / edit.MASTER)
        self.addCleanup(master.close)
        for i in range(COUNT):
            pixel = master.frame(i).getpixel((16, 16))
            self.assertTrue(all(abs(a - b) <= 4 for a, b in zip(pixel, color(i))), (i, pixel, color(i)))

    def editor(self, cut):
        fonts = os.environ.get("CIAREN_SHOWCASE_FONT") or "C:/Windows/Fonts/segoeui.ttf"
        if not Path(fonts).is_file():
            self.skipTest("No UI font; set CIAREN_SHOWCASE_FONT.")
        return edit.Editor(self.take(CUTS[cut]["scenes"]), edit.Fonts(fonts), CUTS[cut])

    def test_the_first_frame_is_the_poster_under_the_headline(self):
        for cut, poster in (("build", 6.5), ("diagnose", 2.5)):
            with self.subTest(cut=cut):
                editor = self.editor(cut)
                _, image, info = next(edit.frames(editor))
                self.assertEqual((info["card"], info["source_t"]), ("opener", poster))
                self.assertEqual(info["headline_box"], [0, 0, edit.W, edit.BAND])
                self.assertEqual(image.getpixel((edit.W // 2, 20)), edit.INK)
                shown = image.getpixel((edit.W // 2, 600))
                frame = round(poster - 0.5) + (12 if cut == "diagnose" else 0)
                self.assertTrue(all(abs(a - b) <= 4 for a, b in zip(shown, color(frame))), shown)

    def test_overlays_follow_the_journal(self):
        editor = self.editor("build")
        self.assertEqual(editor.take.clicks, [(4.0 + edit.GLIDE, [300, 220])])
        self.assertIsNone(editor.body(1.5)[1]["pip"], "No inset before the request is sent.")
        inset = editor.body(2.5)[1]["pip"]
        self.assertTrue(inset and inset[0] < 960 and inset[3] < 640, inset)
        self.assertIsNone(editor.body(3.5)[1]["pip"], "The inset ends when the next callout starts.")
        pops = editor.body(5.1)[1]["pops"]
        self.assertEqual(len(pops), 2)
        for ring, node in zip(pops, NODES):
            self.assertTrue(ring[0] < node["x"] and ring[2] > node["x"] + node["width"], (ring, node))
        self.assertNotIn("pops", editor.body(6.0)[1])
        # One map node at a time, in order, across the usage callout that follows the journal.
        first, second = editor.body(8.5)[1]["walk"], editor.body(9.3)[1]["walk"]
        self.assertTrue(len(first) == len(second) == 1 and first[0][0] < 980 < second[0][0], (first, second))
        early, late = editor.body(8.1)[1]["count"], editor.body(9.5)[1]["count"]
        self.assertEqual(late, "1,234 tokens $0.0012")
        self.assertLess(int(early.split()[0].replace(",", "")), 1234)

    def test_a_story_cut_paces_from_the_journal(self):
        pace = {
            "caption": (1.5, 0.3),
            "after": {"prompt": 2.0},
            "hold": {"usage line": 5.0},
            "skip": {"proposal"},
            "beats": [("Ask", "mark", SCENES[0]), ("Review", "caption", "Build ends")],
        }
        take = edit.Take(self.raw, CUTS["build"]["scenes"], pace)
        self.addCleanup(take.master.close)
        prompt, usage = take.callouts
        self.assertEqual((prompt["callout"], prompt["t1"] - prompt["t0"]), ("prompt", 3.0))
        self.assertEqual((usage["callout"], usage["t1"] - usage["t0"]), ("usage line", 5.0))
        # The two holds push "Build ends" (frame 11) from 11 s to 16 s; it reads for 2.1 s before
        # the next scene's mark.
        self.assertEqual(take.chapters, [(0.0, "Ask"), (16.0, "Review")])
        self.assertAlmostEqual(take.length, 18.1)
        whole = edit.Take(self.raw, None, {"drop": [("Build ends", "Diagnose starts")]})
        self.addCleanup(whole.master.close)
        self.assertEqual((whole.length, whole.joins), (16.0, [11.0]))
        self.assertNotIn("Build ends", [text for _, text in whole.captions])
        read = edit.Take(self.raw, None, {"caption": (1.5, 0.3)})
        self.addCleanup(read.master.close)
        # "Build ends" has one second before the next mark but needs 2.1 s to read.
        self.assertAlmostEqual(dict((text, t) for t, text in read.captions)["Diagnose starts"], 14.1)

    def test_a_kept_take_is_never_overwritten(self):
        with self.assertRaises(Failed):
            edit.archive(self.raw.parent / "take", self.raw)


if __name__ == "__main__":
    unittest.main()
