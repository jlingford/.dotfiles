#!/usr/bin/env python3
"""
Save a "ligand pop" figure from ChimeraX as a print-sized, layered Inkscape SVG

Same figure as ligand_pop.py (`ligpop`), but images are sized for the page
instead of by `pixelSize`: you give the printed width (mm) and resolution (dpi),
and the PNGs are rendered so the molecules fill exactly that many pixels.

Input:
    - The current ChimeraX (v1.12) view: protein plus displayed ligands
    - ligand_outline.py next to this script (tracing + SVG writing)
Output (in ~/Pictures/ChimeraX by default):
    - {stamp}_layer1_{models}.png    full view, cropped to the molecules
    - {stamp}_layer2_{models}.png    ligands only, same crop (pixel-aligned);
                                     + displayed residues with `withresi`
    - {stamp}_ligprint_{models}.svg  Inkscape layers, bottom to top:
        protein  (layer1, 50% opacity)
        outlines (one black filled + stroked path per ligand, incl. ring holes)
        ligands  (layer2)
      The SVG is `printWidth` mm wide (true size), PNGs embedded (base64).
Purpose:
    - `pixelSize` is Angstrom per pixel, so the image size follows the window
      size and zoom, not the page: easy to get a 6000 px, 4 MB PNG by accident.
      Here the size comes from the page instead: 180 mm at 600 dpi is ~4250 px
      wide, whatever the window or zoom.
    - Empty transparent margins around the molecules are trimmed, so all of
      the pixels go to the molecules (no wasted resolution or file size).

Usage (ChimeraX command line):
    open ~/Documents/chimerax_scripts/ligand_pop_print.py  # register `ligprint` and run it once
    ligprint                                 # 180 mm wide (A4 text width) at 600 dpi
    ligprint printWidth 85                   # single journal column
    ligprint dpi 300                         # lighter (1/4 the pixels)
    ligprint stroke 0.3 opacity 0.4          # thinner outlines, fainter protein
    ligprint margin 0                        # crop tight to the molecules
    ligprint withresi                        # keep displayed residues (+ their cartoon) in the top layer, outlined too

\033[1m\033[31mWARNING:\033[0m
    - ChimeraX is a flatpak here, so it cannot start the host's Inkscape; open
      the logged SVG path yourself.
    - `stroke` is in real printed mm here (the SVG is true size), unlike
      `ligpop` where the document was the 96 dpi import size.
    - Silhouette edges are a fixed number of pixels wide, so they look thinner
      the more pixels the image has (e.g. at the default dpi 600).
"""

# TODO:
# - [x] size by print width + dpi instead of pixelSize
# - [x] trim transparent margins (crop both layers identically)
# - [ ] optional printHeight (fit inside a width x height box)
# - [ ] optional silhouette width scaling to match the on-screen look

import importlib.util
import math
import re
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image

from chimerax.atomic import AtomicStructure, Residue
from chimerax.core.commands import CmdDesc, FloatArg, IntArg, NoArg, SaveFolderNameArg, register, run
from chimerax.core.errors import UserError

# ==============================================================================
# Config
# ==============================================================================

COMMAND_NAME = "ligprint"
DEFAULT_OUTDIR = Path.home() / "Pictures" / "ChimeraX"
DEFAULT_PRINT_WIDTH = 180.0  # mm; A4 (210 mm) minus ~15 mm margins = full text width
DEFAULT_DPI = 600  # sharp at A4 width; 300 is the usual minimum for print
DEFAULT_SUPERSAMPLE = 3  # ChimeraX default; 3x3 antialiasing passes at the final size
DEFAULT_STROKE_MM = 0.5  # true printed mm
DEFAULT_MARGIN_MM = 2.0  # transparent border kept around the molecules (+ the stroke)
PREVIEW_WIDTH = 800  # px; quick render used to find where the molecules are
# commands for the ligand-only image
LIGAND_ONLY_CMD = "hide protein target ac; graphics silhouettes false"
# `withresi`: keep displayed residues (atoms + their own cartoon), see hide_cartoon_except_shown
LIGAND_RESI_CMD = "graphics silhouettes false"

# ChimeraX `open script.py` sets __file__; fall back to the repo location
SCRIPT_DIR = Path(globals().get("__file__", Path.home() / "Documents/chimerax_scripts/x")).resolve().parent


def _load_sibling(stem: str):
    """Import a sibling script as a module"""
    name = f"_{COMMAND_NAME}_{stem}"
    path = SCRIPT_DIR / f"{stem}.py"
    if not path.exists():
        raise UserError(f"{COMMAND_NAME}: {path} not found (needed next to this script)")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses resolve their module via sys.modules
    spec.loader.exec_module(mod)
    return mod


lo = _load_sibling("ligand_outline")  # make_ligand_svg + defaults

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


def hide_cartoon_except_shown(session) -> None:
    """Hide the protein cartoon, except on residues that have displayed atoms"""
    for m in session.models.list(type=AtomicStructure):
        res = m.residues
        protein = res.filter(res.polymer_types == Residue.PT_AMINO)
        shown = m.atoms.filter(m.atoms.displays).unique_residues
        (protein - shown).ribbon_displays = False


def save_png(im: Image.Image, path: Path, dpi: int) -> None:
    """PNG with the dpi recorded, so other programs import it at its print size"""
    im.save(path, optimize=True, dpi=(dpi, dpi))


def save_layers(
    session,
    png1: Path,
    png2: Path,
    print_width: float,
    dpi: int,
    supersample: int,
    margin_px: int,
    withresi: bool = False,
) -> tuple[int, float]:
    """Render the full view (png1) and the ligand-only view (png2) for print, then restore the display
    ---
    Both layers are rendered at the same size with the same camera, then cropped
    with the same box (molecules in layer1 + margin), so they stay pixel-aligned.

    Args:
        session: ChimeraX session
        png1, png2: output PNG paths
        print_width: width the molecules should span on the page (mm)
        dpi: print resolution
        supersample: antialiasing passes (n x n)
        margin_px: transparent border kept around the molecules
        withresi: keep displayed residues in png2 (hide only the cartoon)
    Returns:
        (render width used, dpi the PNGs really have at print_width: lower than
        `dpi` if the render was capped at the GPU limit)
    """
    # margins are part of the printed width, so the molecules get the rest
    target_px = max(round(mm_to_px(print_width, dpi)) - 2 * margin_px, 1)

    ##### snapshot the state we're about to change #####
    saved = [
        (m, m.atoms.displays.copy(), m.residues.ribbon_displays.copy())
        for m in session.models.list(type=AtomicStructure)
    ]
    sil_on = session.main_view.silhouette.enabled

    try:
        width, capped = plan_render_width(session, target_px)
        full1 = render(session, width, supersample)
        # layer1 holds everything (the ligands too), so its bbox covers layer2
        box = crop_box(alpha_bbox(full1), margin_px, full1.size)
        if withresi:
            hide_cartoon_except_shown(session)
            run(session, LIGAND_RESI_CMD, log=False)
        else:
            run(session, LIGAND_ONLY_CMD, log=False)
        full2 = render(session, width, supersample)
    finally:
        ##### restore exactly what was there before #####
        for m, atom_disp, ribbon_disp in saved:
            if m.deleted:
                continue
            m.atoms.displays = atom_disp
            m.residues.ribbon_displays = ribbon_disp
        session.main_view.silhouette.enabled = sil_on

    real_dpi = dpi
    if capped:
        # fewer pixels than asked for: keep the printed width, lower the dpi
        real_dpi = dpi * (box[2] - box[0]) / (target_px + 2 * margin_px)
    save_png(full1.crop(box), png1, round(real_dpi))
    save_png(full2.crop(box), png2, round(real_dpi))
    return width, real_dpi


# ==============================================================================
# Command
# ==============================================================================


def ligprint(
    session,
    print_width: float = DEFAULT_PRINT_WIDTH,
    dpi: int = DEFAULT_DPI,
    supersample: int = DEFAULT_SUPERSAMPLE,
    stroke: float = DEFAULT_STROKE_MM,
    margin: float = DEFAULT_MARGIN_MM,
    opacity: float = lo.DEFAULT_OPACITY,
    threshold: float = lo.DEFAULT_THRESHOLD,
    min_area: float = lo.DEFAULT_MIN_AREA,
    gap: int = lo.DEFAULT_GAP,
    outdir: str | None = None,
    withresi: bool = False,
) -> Path:
    """Save both layers at print size and write the layered SVG
    ---
    Returns:
        path of the SVG
    """
    if print_width <= 0 or dpi <= 0:
        raise UserError(f"{COMMAND_NAME}: printWidth and dpi must be positive")
    out = Path(outdir).expanduser() if outdir else DEFAULT_OUTDIR
    out.mkdir(parents=True, exist_ok=True)
    suffix = model_suffix(session)
    stamp = f"{datetime.now():%Y-%m-%d_%H-%M-%S}"
    base, i = stamp, 1
    while list(out.glob(f"{stamp}_*{suffix}.*")):  # repeat runs within one second
        i += 1
        stamp = f"{base}-{i}"
    png1 = out / f"{stamp}_layer1{suffix}.png"
    png2 = out / f"{stamp}_layer2{suffix}.png"
    svg = out / f"{stamp}_{COMMAND_NAME}{suffix}.svg"

    # keep the whole outline stroke inside the image as well as the margin
    margin_px = math.ceil(mm_to_px(max(margin, 0) + stroke / 2, dpi))

    session.logger.status(f"{COMMAND_NAME}: rendering images...", log=False)
    width, real_dpi = save_layers(session, png1, png2, print_width, dpi, supersample, margin_px, withresi)

    session.logger.status(f"{COMMAND_NAME}: tracing ligands...", log=False)
    with Image.open(png1) as im:
        w_px, h_px = im.size
    # true print size: the PNGs' own pixels at `dpi`
    width_mm = w_px / real_dpi * 25.4
    try:
        n, layout = lo.make_ligand_svg(
            png1, png2, svg,
            stroke_mm=stroke, width_mm=width_mm, opacity=opacity,
            threshold=threshold, min_area=min_area, gap_px=gap,
        )
    except ValueError as e:
        raise UserError(f"{COMMAND_NAME}: {e}")

    mb = (png1.stat().st_size + png2.stat().st_size) / 1e6
    session.logger.info(
        f"{COMMAND_NAME}: {n} ligand outline(s) -> {svg}\n"
        f"    {layout.width_mm:.0f} x {layout.height_mm:.0f} mm at {real_dpi:.0f} dpi = "
        f"{w_px} x {h_px} px (PNGs {mb:.1f} MB), stroke {stroke:g} mm ({layout.stroke_px:.1f} px)"
    )
    if real_dpi < dpi:
        session.logger.warning(
            f"{COMMAND_NAME}: only {real_dpi:.0f} dpi: render capped at the GPU limit ({width} px wide) "
            f"because the molecules fill a small part of the window. Zoom in (e.g. `view`) for {dpi} dpi."
        )
    if n == 0:
        how = "after hiding the protein cartoon" if withresi else f"after `{LIGAND_ONLY_CMD}`"
        session.logger.warning(f"{COMMAND_NAME}: no ligands found in {png2.name} (nothing displayed {how}?)")
    return svg


def register_command(session) -> None:
    desc = CmdDesc(
        keyword=[
            ("print_width", FloatArg),
            ("dpi", IntArg),
            ("supersample", IntArg),
            ("stroke", FloatArg),
            ("margin", FloatArg),
            ("opacity", FloatArg),
            ("threshold", FloatArg),
            ("min_area", FloatArg),
            ("gap", IntArg),
            ("outdir", SaveFolderNameArg),
            ("withresi", NoArg),
        ],
        synopsis="save print-sized protein + ligand PNGs and a layered Inkscape SVG with outlined ligands",
    )
    register(COMMAND_NAME, desc, ligprint, logger=session.logger)


def main(session) -> None:
    """Workflow:
    ---
    main
     ├── register_command   (`ligprint`)
     └── ligprint
          ├── save_layers
          │    ├── plan_render_width   (preview -> molecules' share of the window -> render width)
          │    ├── render x2           (layer1 full view, layer2 ligands only, restore display)
          │    └── crop both to layer1's molecules + margin, save PNGs with dpi
          └── lo.make_ligand_svg       (alpha -> regions -> contours -> true-size Inkscape SVG)
    """
    register_command(session)
    ligprint(session)


# ChimeraX `open script.py` runs this file with `session` in its globals
if "session" in globals():
    main(globals()["session"])
