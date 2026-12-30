"""Animations as pictures and video: GIF, animated PNG and WebP, and MP4, MOV and WebM.

Each takes a ``draw.animate.Timeline``, or a list of drawings shown one after another (the
frames ``draw.svg_frames`` takes, such as those of ``routing.views.fill_frames``). ``animated``
makes an image with Pillow (``ictdesign[png]``). ``video`` makes a video with FFmpeg, a program
of its own to install (https://ffmpeg.org); the library only runs it.

For a web page, ``Timeline.svg`` is smaller and stays sharp at any size. These are for the places
that take no SVG: a chat, an email, a slide, a video.

>>> from ictdesign.draw import Drawing, Meta, Rect
>>> from ictdesign.draw.animate import Timeline
>>> d = Drawing(view=(0, 0, 40, 20)).add(Rect(5, 5, 10, 10, fill="#2a78d6", meta=Meta("box")))
>>> story = Timeline(d, hold_s=1).slide_in("box", dx=20, for_s=1)
>>> animated(story, "gif", width_px=80, fps=5)[:6]
b'GIF89a'
"""

from __future__ import annotations

import io
import itertools
import shutil
import subprocess
from collections.abc import Iterator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..errors import ICTDesignError
from .animate import Timeline
from .drawing import Drawing

if TYPE_CHECKING:
    from PIL.Image import Image

__all__ = ["IMAGES", "VIDEOS", "MovieError", "animated", "save", "video"]

IMAGES = ("gif", "png", "webp")
_BT709 = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
_H264 = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]
VIDEOS: dict[str, list[str]] = {  # each kind of video, and how FFmpeg encodes it
    "mp4": [*_H264, *_BT709, "-movflags", "+faststart"],
    "mov": [*_H264, *_BT709, "-movflags", "+faststart"],
    "webm": ["-c:v", "libvpx-vp9", "-crf", "24", "-b:v", "0", "-pix_fmt", "yuv420p", *_BT709],
}
CREDIT = "ictdesign.dev"
BATCH = 64  # frames drawn before they are written, so a long video never fills memory


class MovieError(ICTDesignError):
    """An animation that can't be written: no frames, an unknown kind of file, or no FFmpeg."""


def animated(what: Timeline | Sequence[Drawing], format: str = "gif", *, fps: float = 15,
             frame_s: float | Sequence[float] = 1.5, width_px: int = 960,
             loops: int | None = None, workers: int = 1, **options: Any) -> bytes:  # fmt: skip
    """An animated image. GIF plays everywhere, in 256 colors; PNG and WebP keep every color.
    A moment in which nothing moves is one long frame, so a hold costs nothing.

    Parameters
    ----------
    what
        The timeline, or drawings to show in turn.
    format
        ``"gif"``, ``"png"`` or ``"webp"``.
    fps
        A timeline's frames a second. A GIF times its frames in hundredths of a second.
    frame_s
        How long each drawing of a list shows, in seconds: one time for all, or one each.
    width_px
        The width in pixels, the height in proportion.
    loops
        How many times it plays; None plays on and on.
    workers
        How many processes draw the frames. With more than 1, a script calls this under
        ``if __name__ == "__main__":``.
    **options
        Options for ``draw.png.to_image``, such as ``theme`` or ``background``.

    Returns
    -------
    bytes
        The image file's bytes.

    Raises
    ------
    MovieError
        If the format is unknown or there are no frames.
    """
    if format not in IMAGES:
        raise MovieError(f"An animated image is one of {', '.join(IMAGES)}, not {format!r}.")
    if loops is not None and loops < 1:
        raise MovieError(f"loops must be 1 or more, or None for no end, not {loops}.")
    shots = _shots(what, fps, frame_s)
    images, starts, clock = [], [], 0.0
    last: Image | None = None
    for img, seconds in _images(shots, width_px, workers, options):
        if last is None or img.tobytes() != last.tobytes():  # else the last one stays longer
            images.append(img)
            starts.append(clock)
            last = img
        clock += seconds
    # Whole steps of the format's clock, from the running time, so rounding never adds up
    tick = 10 if format == "gif" else 1
    marks = [round(1000 * s / tick) * tick for s in (*starts, clock)]
    lasts = [max(b - a, tick) for a, b in itertools.pairwise(marks)]
    more: dict[str, Any] = {}
    if format == "gif":
        images = _one_palette(images)
        more = {"optimize": False, "disposal": 1, "comment": CREDIT.encode()}
        if loops != 1:  # a GIF says how often it plays again
            more["loop"] = 0 if loops is None else loops - 1
    elif format == "png":
        from PIL.PngImagePlugin import PngInfo

        more = {"loop": loops or 0, "pnginfo": PngInfo()}
        more["pnginfo"].add_itxt("Software", CREDIT)
    else:
        more = {"loop": loops or 0, "lossless": True}
    out = io.BytesIO()
    images[0].save(out, format.upper(), save_all=True, append_images=images[1:],
                   duration=lasts, **more)  # fmt: skip
    return out.getvalue()


def video(what: Timeline | Sequence[Drawing], path: str | Path, *, fps: float = 30,
          frame_s: float | Sequence[float] = 1.5, width_px: int = 1920,
          workers: int = 1, ffmpeg: str = "ffmpeg", **options: Any) -> Path:  # fmt: skip
    """A video file: MP4 or MOV (H.264), or WebM (VP9), by the path's ending. It is silent, in
    the colors of the drawing (BT.709), and ready to stream or to cut into another video.

    Parameters
    ----------
    what
        The timeline, or drawings to show in turn.
    path
        The file to write; one that is there is replaced.
    fps
        Frames a second.
    frame_s
        How long each drawing of a list shows, in seconds: one time for all, or one each.
    width_px
        The width in pixels, the height in proportion; both are made even, as video needs.
    workers
        How many processes draw the frames. With more than 1, a script calls this under
        ``if __name__ == "__main__":``.
    ffmpeg
        The FFmpeg program, by name or path.
    **options
        Options for ``draw.png.to_image``, such as ``theme`` or ``background``.

    Returns
    -------
    Path
        The file.

    Raises
    ------
    MovieError
        If the ending is unknown, there are no frames, or FFmpeg isn't installed or fails.
    """
    path = Path(path)
    kind = path.suffix.lower().lstrip(".")
    if kind not in VIDEOS:
        raise MovieError(f"A video's name ends in .{', .'.join(VIDEOS)}, not {path.suffix!r}.")
    program = shutil.which(ffmpeg)
    if program is None:
        raise MovieError(f"Video needs FFmpeg, and there is no {ffmpeg!r} here: install it from "
                         "https://ffmpeg.org, or make a GIF or an SVG instead.")  # fmt: skip
    shots = _shots(what, fps, frame_s)
    pictures = _images(shots, width_px + width_px % 2, workers, options)
    first, first_s = next(pictures)
    w, h = first.width, first.height + first.height % 2
    title = what.drawing.title if isinstance(what, Timeline) else what[0].title
    command = [program, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{w}x{h}", "-r", f"{fps:g}", "-i", "-", "-an",
               "-vf", "scale=in_range=pc:out_range=tv:out_color_matrix=bt709",
               *VIDEOS[kind], "-metadata", f"title={title}", "-metadata", f"comment={CREDIT}",
               str(path)]  # fmt: skip
    run = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert run.stdin is not None and run.stderr is not None
    written, clock = 0, 0.0
    try:
        for img, seconds in itertools.chain([(first, first_s)], pictures):
            raw = _even(img, h).tobytes()
            clock += seconds
            until = max(round(clock * fps), written + 1)
            for _ in range(until - written):
                run.stdin.write(raw)
            written = until
        run.stdin.close()
    except BrokenPipeError:  # FFmpeg stopped: it says why below
        pass
    except BaseException:
        run.kill()
        raise
    said = run.stderr.read().decode(errors="replace").strip()
    if run.wait():
        raise MovieError(f"FFmpeg couldn't write {path.name}: {said or 'no reason given'}")
    return path


def save(what: Timeline | Sequence[Drawing], path: str | Path, **options: Any) -> Path:
    """The animation as a file of the kind its name says: an image (``animated``) or a video
    (``video``).

    Parameters
    ----------
    what
        The timeline, or drawings to show in turn.
    path
        The file to write, ending in one of ``IMAGES`` or ``VIDEOS``.
    **options
        Options for ``animated`` or ``video``.

    Returns
    -------
    Path
        The file.

    Raises
    ------
    MovieError
        If the ending is none of them.
    """
    path = Path(path)
    kind = path.suffix.lower().lstrip(".")
    if kind in VIDEOS:
        return video(what, path, **options)
    if kind not in IMAGES:
        raise MovieError(f"An animation's name ends in .svg, .{', .'.join((*IMAGES, *VIDEOS))}, "
                         f"not {path.suffix!r}.")  # fmt: skip
    path.write_bytes(animated(what, kind, **options))
    return path


# --- frames ------------------------------------------------------------------------------------

Shot = tuple[Drawing, float]  # a drawing and how long it shows, in seconds


def _shots(what: Timeline | Sequence[Drawing], fps: float,
           frame_s: float | Sequence[float]) -> Iterator[Shot]:  # fmt: skip
    if isinstance(what, Timeline):
        return ((what.at(t), 1 / fps) for t in what.frame_times(fps))
    drawings = list(what)
    if not drawings:
        raise MovieError("Give at least one drawing.")
    if isinstance(frame_s, int | float):
        times = [float(frame_s)] * len(drawings)
    else:
        times = [float(t) for t in frame_s]
    if len(times) != len(drawings) or any(not t > 0 for t in times):
        raise MovieError(f"Give one positive time for each of the {len(drawings)} drawings, or "
                         "one for all.")  # fmt: skip
    return iter(
        [(replace(d, view=drawings[0].view), t) for d, t in zip(drawings, times, strict=True)]
    )


def _images(shots: Iterator[Shot], width_px: int, workers: int,
            options: dict[str, Any]) -> Iterator[tuple[Image, float]]:  # fmt: skip
    """Each frame drawn, in order; frames alike are drawn once."""
    if workers <= 1:
        last: Drawing | None = None
        for d, seconds in shots:
            if last is None or d != last:
                last, img = d, _image(d, width_px, options)
            yield img, seconds
        return
    from concurrent.futures import ProcessPoolExecutor
    from functools import partial

    with ProcessPoolExecutor(workers) as pool:
        draw = partial(_image, width_px=width_px, options=options)
        while batch := list(itertools.islice(shots, BATCH)):
            runs = [(d, [s for _, s in run]) for d, run in _alike(batch)]
            for img, (_, times) in zip(pool.map(draw, [d for d, _ in runs]), runs, strict=True):
                for seconds in times:
                    yield img, seconds


def _alike(shots: list[Shot]) -> list[tuple[Drawing, list[Shot]]]:
    out: list[tuple[Drawing, list[Shot]]] = []
    for shot in shots:
        if out and out[-1][0] == shot[0]:
            out[-1][1].append(shot)
        else:
            out.append((shot[0], [shot]))
    return out


def _image(d: Drawing, width_px: int, options: dict[str, Any]) -> Image:
    from .png import to_image

    img = to_image(d, width_px=width_px, **options)
    return img if options.get("background", "") is None else img.convert("RGB")


def _even(img: Image, height: int) -> Image:
    """An opaque picture ``height`` high, its last row repeated when it is one short."""
    img = img.convert("RGB")
    if img.height == height:
        return img
    from PIL import Image as Pictures

    out = Pictures.new("RGB", (img.width, height))
    out.paste(img, (0, height - img.height))
    out.paste(img, (0, 0))
    return out


def _one_palette(images: list[Image]) -> list[Image]:
    """GIF frames in one set of 256 colors, chosen from frames through the whole animation, so
    no color flickers from one to the next."""
    from PIL import Image as Pictures

    if images[0].mode != "RGB":  # a clear page: each frame keeps its own colors
        return images
    step = max(1, len(images) // 12)
    picked = [*images[::step], images[-1]]
    w, h = images[0].size
    all_of_them = Pictures.new("RGB", (w, h * len(picked)))
    for i, img in enumerate(picked):
        all_of_them.paste(img, (0, i * h))
    palette = all_of_them.quantize(256, method=Pictures.Quantize.MEDIANCUT)
    return [i.quantize(palette=palette, dither=Pictures.Dither.NONE) for i in images]
