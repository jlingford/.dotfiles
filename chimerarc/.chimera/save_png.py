#!/usr/bin/env python3
"""
Quick-save the current ChimeraX view as a print-sized, trimmed PNG

Same image sizing as ligand_pop_print.py (`ligprint`), for a single PNG of
the whole view: you give the printed width (mm) and resolution (dpi), and the
PNG is rendered so the molecules fill exactly that many pixels.

Input:
    - The current ChimeraX (v1.12) view
Output (in ~/Pictures/ChimeraX by default):
    - {stamp}_{models}.png    full view, transparent background, cropped to the
                              molecules, dpi recorded in the PNG
Purpose:
    - `pixelSize` is Angstrom per pixel, so the image size follows the window
      size and zoom, not the page: easy to get a 6000 px, 4 MB PNG by accident.
      Here the size comes from the page instead: 180 mm at 600 dpi is ~4250 px
      wide, whatever the window or zoom.
    - Empty transparent margins around the molecules are trimmed, so all of
      the pixels go to the molecules (no wasted resolution or file size).

Usage (ChimeraX command line):
    open ~/Documents/chimerax_scripts/quicksave.py  # register `qsave` and run it once
    qsave                                    # 180 mm wide (A4 text width) at 600 dpi
    qsave printWidth 85                      # single journal column
    qsave dpi 300                            # lighter (1/4 the pixels)
    qsave margin 0                           # crop tight to the molecules
    qsave outdir ~/Desktop

From another script (e.g. saveloop.py): load this file as a module and call
    quicksave(session, path=Path("out.png"))  # saves exactly there (overwrites)

\033[1m\033[31mWARNING:\033[0m
    - If the molecules fill only a small part of the window, the render can hit
      the GPU's max framebuffer size: the PNG then keeps the printed width at a
      lower dpi (logged as a warning). Zoom in (e.g. `view`) to avoid it.
    - Silhouette edges are a fixed number of pixels wide, so they look thinner
      the more pixels the image has (e.g. at the default dpi 600).
"""

# TODO:
# - [x] size by print width + dpi instead of pixelSize
# - [x] trim transparent margins
# - [ ] optional printHeight (fit inside a width x height box)

import math
import re
from datetime import datetime
from pathlib import Path

from PIL import Image

from chimerax.atomic import AtomicStructure
from chimerax.core.commands import CmdDesc, FloatArg, IntArg, SaveFolderNameArg, register
from chimerax.core.errors import UserError

# ==============================================================================
# Config
# ==============================================================================

COMMAND_NAME = "qsave"
DEFAULT_OUTDIR = Path.home() / "Pictures" / "ChimeraX"
DEFAULT_PRINT_WIDTH = 180.0  # mm; A4 (210 mm) minus ~15 mm margins = full text width
DEFAULT_DPI = 600  # sharp at A4 width; 300 is the usual minimum for print
DEFAULT_SUPERSAMPLE = 3  # ChimeraX default; 3x3 antialiasing passes at the final size
DEFAULT_MARGIN_MM = 2.0  # transparent border kept around the molecules
PREVIEW_WIDTH = 800  # px; quick render used to find where the molecules are

# ==============================================================================
# Image saving
# ==============================================================================


def model_suffix(session) -> str:
    """'_name1+name2' from the visible atomic structures (unique, filename-safe)"""
    names = []
    for m in session.models.list(type=AtomicStructure):
        if not m.visible:
            continue
        n = re.sub(r"[^\w.-]+", "_", Path(m.name).stem)
        if n not in names:
            names.append(n)
    return "_" + "+".join(names) if names else ""


def mm_to_px(mm: float, dpi: float) -> float:
    return mm / 25.4 * dpi


def render(session, width: int, supersample: int | None) -> Image.Image:
    """RGBA image of the current view, `width` px wide (height follows the window aspect)"""
    view = session.main_view
    view.render.make_current()
    im = view.image(width=width, supersample=supersample, transparent_background=True)
    if im is None:
        raise UserError(f"{COMMAND_NAME}: rendering a {width} px wide image failed (too large for the GPU?)")
    return im


def alpha_bbox(im: Image.Image) -> tuple[int, int, int, int] | None:
    """(left, top, right, bottom) of the non-transparent pixels, or None if empty"""
    return im.getchannel("A").getbbox()


def plan_render_width(session, target_px: int) -> tuple[int, bool]:
    """Full-view render width at which the molecules come out `target_px` wide
    ---
    A quick low-res preview finds what fraction of the window width the
    molecules span; the full render is scaled up so that span = target_px.

    Returns:
        (render width in px, True if capped by the GPU's max framebuffer size)
    """
    preview = render(session, PREVIEW_WIDTH, supersample=None)
    box = alpha_bbox(preview)
    if box is None:
        raise UserError(f"{COMMAND_NAME}: nothing is displayed")
    # +2 preview px so rounding never leaves the molecules short of target_px
    frac = min((box[2] - box[0] + 2) / preview.width, 1.0)
    width = math.ceil(target_px / frac)

    view = session.main_view
    win_w, win_h = view.window_size
    max_px = view.render.max_framebuffer_size() or 16384
    # the height follows the window aspect, so it must fit too
    max_w = int(min(max_px, max_px * win_w / win_h))
    if width > max_w:
        return max_w, True
    return width, False


def crop_box(
    box: tuple[int, int, int, int], pad: int, size: tuple[int, int]
) -> tuple[int, int, int, int]:
    """Grow a bbox by `pad` px on each side, clipped to the image"""
    left, top, right, bottom = box
    return (max(left - pad, 0), max(top - pad, 0), min(right + pad, size[0]), min(bottom + pad, size[1]))


def save_png(im: Image.Image, path: Path, dpi: int) -> None:
    """PNG with the dpi recorded, so other programs import it at its print size"""
    im.save(path, optimize=True, dpi=(dpi, dpi))


def save_trimmed(
    session,
    path: Path,
    print_width: float,
    dpi: int,
    supersample: int,
    margin_px: int,
) -> tuple[int, int, float, int | None]:
    """Render the current view for print, crop it to the molecules + margin, save the PNG
    ---
    Args:
        session: ChimeraX session
        path: output PNG path
        print_width: width the image should span on the page (mm, margins included)
        dpi: print resolution
        supersample: antialiasing passes (n x n)
        margin_px: transparent border kept around the molecules
    Returns:
        (PNG width px, PNG height px, dpi the PNG really has at print_width,
        render width if capped at the GPU limit else None)
    """
    # margins are part of the printed width, so the molecules get the rest
    target_px = max(round(mm_to_px(print_width, dpi)) - 2 * margin_px, 1)
    width, capped = plan_render_width(session, target_px)
    full = render(session, width, supersample)
    bbox = alpha_bbox(full)
    if bbox is None:
        raise UserError(f"{COMMAND_NAME}: nothing is displayed")
    box = crop_box(bbox, margin_px, full.size)

    real_dpi = float(dpi)
    if capped:
        # fewer pixels than asked for: keep the printed width, lower the dpi
        real_dpi = dpi * (box[2] - box[0]) / (target_px + 2 * margin_px)
    im = full.crop(box)
    save_png(im, path, round(real_dpi))
    return im.width, im.height, real_dpi, width if capped else None


# ==============================================================================
# Command
# ==============================================================================


def quicksave(
    session,
    print_width: float = DEFAULT_PRINT_WIDTH,
    dpi: int = DEFAULT_DPI,
    supersample: int = DEFAULT_SUPERSAMPLE,
    margin: float = DEFAULT_MARGIN_MM,
    outdir: str | None = None,
    path: Path | None = None,
) -> Path:
    """Save the current view as a print-sized, trimmed PNG
    ---
    Args:
        path: save exactly here (overwrites); otherwise a timestamped name in outdir
    Returns:
        path of the PNG
    """
    if print_width <= 0 or dpi <= 0:
        raise UserError(f"{COMMAND_NAME}: printWidth and dpi must be positive")
    if path is None:
        out = Path(outdir).expanduser() if outdir else DEFAULT_OUTDIR
        out.mkdir(parents=True, exist_ok=True)
        suffix = model_suffix(session)
        stamp = f"{datetime.now():%Y-%m-%d_%H-%M-%S}"
        base, i = stamp, 1
        while (out / f"{stamp}{suffix}.png").exists():  # repeat runs within one second
            i += 1
            stamp = f"{base}-{i}"
        path = out / f"{stamp}{suffix}.png"
    else:
        path = Path(path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)

    margin_px = math.ceil(mm_to_px(max(margin, 0), dpi))

    session.logger.status(f"{COMMAND_NAME}: rendering image...", log=False)
    w_px, h_px, real_dpi, capped_width = save_trimmed(session, path, print_width, dpi, supersample, margin_px)

    width_mm = w_px / real_dpi * 25.4
    height_mm = h_px / real_dpi * 25.4
    mb = path.stat().st_size / 1e6
    session.logger.info(
        f"{COMMAND_NAME}: -> {path}\n"
        f"    {width_mm:.0f} x {height_mm:.0f} mm at {real_dpi:.0f} dpi = {w_px} x {h_px} px ({mb:.1f} MB)"
    )
    if capped_width is not None:
        session.logger.warning(
            f"{COMMAND_NAME}: only {real_dpi:.0f} dpi: render capped at the GPU limit ({capped_width} px wide) "
            f"because the molecules fill a small part of the window. Zoom in (e.g. `view`) for {dpi} dpi."
        )
    return path


def register_command(session) -> None:
    desc = CmdDesc(
        keyword=[
            ("print_width", FloatArg),
            ("dpi", IntArg),
            ("supersample", IntArg),
            ("margin", FloatArg),
            ("outdir", SaveFolderNameArg),
        ],
        synopsis="save the current view as a print-sized PNG trimmed to the molecules",
    )
    register(COMMAND_NAME, desc, quicksave, logger=session.logger)


def main(session) -> None:
    """Workflow:
    ---
    main
     ├── register_command   (`qsave`)
     └── quicksave
          └── save_trimmed
               ├── plan_render_width   (preview -> molecules' share of the window -> render width)
               ├── render              (full view, transparent background)
               └── crop to the molecules + margin, save PNG with dpi
    """
    register_command(session)
    quicksave(session)


# ChimeraX `open script.py` runs this file with `session` in its globals
if "session" in globals():
    main(globals()["session"])
