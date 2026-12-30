"""Animated images and video of a timeline (``draw.movie``), and ``ictutils animate``."""

import io
import json
import shutil
import subprocess

import pytest

from ictdesign import cli
from ictdesign.draw import Drawing, Meta, Rect
from ictdesign.draw.animate import Timeline
from ictdesign.draw.movie import MovieError, animated, save, video

Image = pytest.importorskip("PIL.Image")
needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
                                  reason="FFmpeg isn't installed")  # fmt: skip


def page(x: float = 5) -> Drawing:
    return Drawing(view=(0, 0, 40, 21), title="A box").add(
        Rect(x, 5, 10, 10, fill="#2a78d6", meta=Meta("box")))  # fmt: skip


def story() -> Timeline:
    return Timeline(page(), hold_s=1).slide_in("box", dx=20, for_s=1)


def read(data: bytes) -> tuple[list[int], object]:
    img = Image.open(io.BytesIO(data))
    times = []
    for i in range(img.n_frames):
        img.seek(i)
        times.append(round(img.info["duration"]))
    return times, img


class TestAnimated:
    @pytest.mark.parametrize("kind", ["gif", "png", "webp"])
    def test_frames_time_and_colors(self, kind):
        data = animated(story(), kind, width_px=80, fps=10)
        img = Image.open(io.BytesIO(data))
        assert (img.format.lower(), img.size, img.info["loop"]) == (kind, (80, 42), 0)
        img.seek(img.n_frames - 1)
        r, g, b = img.convert("RGB").getpixel((20, 20))
        assert abs(r - 0x2A) + abs(g - 0x78) + abs(b - 0xD6) <= 6

    def test_a_hold_is_one_long_frame(self):
        times, _ = read(animated(story(), "gif", width_px=80, fps=10))
        assert sum(times) == 2000
        assert times[-1] >= 1000
        assert len(times) <= 11

    def test_a_list_of_drawings_with_a_time_each(self):
        times, img = read(animated([page(5), page(15), page(25)], frame_s=[0.5, 1, 2], loops=2))
        assert times == [500, 1000, 2000]
        assert img.info["loop"] == 1  # once more

    def test_more_processes_give_the_same_file(self):
        assert animated(story(), width_px=60, fps=5) == animated(story(), width_px=60, fps=5,
                                                                 workers=2)  # fmt: skip

    @pytest.mark.parametrize(
        "bad",
        [
            lambda: animated(story(), "bmp"),
            lambda: animated([]),
            lambda: animated([page()], frame_s=[1, 2]),
            lambda: animated(story(), loops=0),
            lambda: save(story(), "a.txt"),
            lambda: video(story(), "a.avi"),
            lambda: video(story(), "a.mp4", ffmpeg="no-such-program"),
        ],
    )
    def test_mistakes_say_what_to_change(self, bad):
        with pytest.raises(MovieError):
            bad()


@needs_ffmpeg
class TestVideo:
    def test_size_length_and_colors(self, tmp_path):
        path = video(story(), tmp_path / "box.mp4", width_px=161, fps=10)
        said = subprocess.run(
            ["ffprobe", "-v", "error", "-count_frames", "-of", "json", "-show_streams",
             "-show_format", str(path)], capture_output=True, text=True, check=True)  # fmt: skip
        info = json.loads(said.stdout)
        stream = info["streams"][0]
        assert (stream["width"], stream["height"]) == (162, 86)  # even
        assert (stream["nb_read_frames"], stream["pix_fmt"]) == ("20", "yuv420p")
        assert info["format"]["tags"]["title"] == "A box"
        assert info["format"]["tags"]["comment"] == "ictdesign.dev"
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", "1", "-f",
                              "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout  # fmt: skip
        assert min(raw[:3]) >= 253  # white paper stays white

    def test_what_ffmpeg_says_is_passed_on(self, tmp_path):
        with pytest.raises(MovieError, match="FFmpeg couldn't write"):
            video(story(), tmp_path / "no-folder" / "box.mp4", width_px=80, fps=5)


STORY = """
from ictdesign.draw import Drawing, Meta, Rect
from ictdesign.draw.animate import Timeline
print("drawing")
d = Drawing(view=(0, 0, 40, 20)).add(Rect(5, 5, 10, 10, meta=Meta("box")))
story = Timeline(d, hold_s=1).show("box", for_s=1)
other = Timeline(d).hide("box")
"""


class TestCommand:
    def run(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        return cli.main(["animate", *argv], out, err), out.getvalue(), err.getvalue()

    def test_writes_the_file_its_name_asks_for(self, tmp_path):
        file = tmp_path / "scene.py"
        file.write_text(STORY)
        code, out, _ = self.run(str(file), "-o", str(tmp_path / "a.svg"), "--json")
        assert (code, json.loads(out)["seconds"]) == (0, 2)
        assert b"@keyframes" in (tmp_path / "a.svg").read_bytes()
        gif = tmp_path / "a.gif"
        assert self.run(str(file), "-o", str(gif), "--width", "50", "--fps", "5")[0] == 0
        assert Image.open(gif).width == 50

    def test_mistakes_exit_2_and_say_why(self, tmp_path):
        file = tmp_path / "scene.py"
        file.write_text(STORY.replace("story =", "first ="))
        svg = str(tmp_path / "a.svg")
        for argv, said in (
            ((str(file), "-o", svg), "say which with --name"),
            ((str(file), "-o", svg, "--name", "third"), "no Timeline named third"),
            ((str(file), "-o", svg, "--fps", "5"), "--fps doesn't apply"),
            ((str(file), "-o", str(tmp_path / "a.txt")), "--out ends in"),
            ((str(tmp_path / "none.py"), "-o", svg), "no file"),
        ):
            code, _, err = self.run(*argv)
            assert (code, said in err) == (2, True), err
        assert self.run(str(file), "-o", svg, "--name", "other")[0] == 0
