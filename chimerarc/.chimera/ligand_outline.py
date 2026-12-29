#!/usr/bin/env python3
"""
Trace ligand outlines from a transparent PNG and build a layered Inkscape SVG

Input:
    - protein PNG (layer1: full view) and ligand PNG (layer2: ligands only),
      same size, transparent background (as saved by ligand_pop.py)
Output:
    - Inkscape SVG with three layers, bottom to top:
        protein  (layer1 image, semi-transparent)
        outlines (one black filled + stroked path per ligand)
        ligands  (layer2 image)
Purpose:
    - Replaces the manual Inkscape workflow: Alpha-mode bucket fill on each
      ligand, black stroke, layer ordering, 50% protein opacity
    - No ChimeraX imports: used by ligand_pop.py, and runnable on its own

Usage (standalone, e.g. to redo an SVG from existing PNGs):
    python3 ligand_outline.py -p layer1.png -l layer2.png -o out.svg --stroke 5
"""

# TODO:
# - [x] connected components of the ligand alpha -> one path per ligand
# - [x] outer edge + ring holes (evenodd), sub-pixel contours
# - [ ] optional per-ligand colours for the fill / stroke

import argparse
import base64
import sys
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np
from contourpy import LineType, contour_generator
from PIL import Image
from scipy import ndimage

# ==============================================================================
# Defaults
# ==============================================================================

DEFAULT_THRESHOLD = 0.5  # alpha (0-1) edge level, like the bucket's Alpha mode
DEFAULT_MIN_AREA = 0.0002  # drop regions smaller than this fraction of the image area
DEFAULT_GAP = 0  # px; closing radius to join a ligand split into pieces
DEFAULT_STROKE_MM = 5.0
DEFAULT_OPACITY = 0.5
DEFAULT_SIMPLIFY = 0.5  # px; Douglas-Peucker tolerance
INKSCAPE_DPI = 96.0  # Inkscape's default import size: 1 px = 25.4/96 mm
PAD = 2  # px around each region so antialiased edges are traced fully

# ==============================================================================
# Tracing
# ==============================================================================


def load_alpha(png: Path) -> np.ndarray:
    """Alpha channel of a PNG as floats in 0-1
    ---
    Args:
        png: image path
    Returns:
        (H, W) float32 array
    """
    with Image.open(png) as im:
        return np.asarray(im.convert("RGBA"))[..., 3].astype(np.float32) / 255.0


def ligand_regions(
    alpha: np.ndarray,
    threshold: float = DEFAULT_THRESHOLD,
    min_area_px: int = 0,
    gap_px: int = 0,
) -> list[np.ndarray]:
    """Split the opaque part of the ligand image into separate ligands
    ---
    Each connected region is one ligand: the same thing one Alpha-mode bucket
    fill click would select. Holes (e.g. ring centres) are not part of the region.

    Args:
        alpha: (H, W) alpha in 0-1
        threshold: alpha level counted as opaque
        min_area_px: regions with fewer pixels are dropped (stray ions, specks)
        gap_px: binary closing radius; > 0 joins pieces closer than ~2*gap_px
    Returns:
        boolean masks, one per ligand, largest first
    """
    opaque = alpha > threshold
    if gap_px > 0:
        struct = ndimage.generate_binary_structure(2, 1)
        joined = ndimage.binary_closing(opaque, struct, iterations=gap_px)
    else:
        joined = opaque
    labels, n = ndimage.label(joined, structure=np.ones((3, 3), bool))  # 8-connected
    if n == 0:
        return []
    labels[~opaque] = 0  # closing only decides grouping; keep the real pixels
    areas = ndimage.sum_labels(np.ones_like(labels), labels, index=np.arange(1, n + 1))
    order = np.argsort(areas)[::-1]
    return [labels == (i + 1) for i in order if areas[i] >= max(min_area_px, 1)]


def simplify_ring(points: np.ndarray, tol: float) -> np.ndarray:
    """Douglas-Peucker simplification of a closed ring
    ---
    Args:
        points: (N, 2) ring, first point repeated at the end
        tol: max distance (px) a removed point may lie from the kept line
    Returns:
        simplified (M, 2) ring, still closed
    """
    if tol <= 0 or len(points) < 5:
        return points
    keep = np.zeros(len(points), bool)
    keep[0] = keep[-1] = True
    # split the ring at the point furthest from the start so both halves are open lines
    far = int(np.argmax(np.linalg.norm(points - points[0], axis=1)))
    keep[far] = True
    stack = [(0, far), (far, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        seg = points[b] - points[a]
        rel = points[a + 1 : b] - points[a]
        norm = np.hypot(*seg)
        if norm == 0:
            dist = np.hypot(rel[:, 0], rel[:, 1])
        else:
            dist = np.abs(seg[0] * rel[:, 1] - seg[1] * rel[:, 0]) / norm
        i = int(np.argmax(dist))
        if dist[i] > tol:
            mid = a + 1 + i
            keep[mid] = True
            stack += [(a, mid), (mid, b)]
    return points[keep]


def trace_region(
    alpha: np.ndarray,
    mask: np.ndarray,
    threshold: float = DEFAULT_THRESHOLD,
    simplify: float = DEFAULT_SIMPLIFY,
) -> list[np.ndarray]:
    """Sub-pixel outline of one ligand: outer edge plus every hole edge
    ---
    Args:
        alpha: (H, W) alpha in 0-1
        mask: this ligand's pixels (from ligand_regions)
        threshold: contour level
        simplify: Douglas-Peucker tolerance in px (0 = off)
    Returns:
        closed rings as (N, 2) arrays of (x, y) in pixel-centre coordinates
    """
    rows, cols = np.nonzero(mask)
    r0 = max(rows.min() - PAD, 0)
    c0 = max(cols.min() - PAD, 0)
    r1 = min(rows.max() + PAD + 1, alpha.shape[0])
    c1 = min(cols.max() + PAD + 1, alpha.shape[1])
    # keep only this ligand's alpha (grown slightly for its antialiased rim)
    near = ndimage.binary_dilation(mask[r0:r1, c0:c1], iterations=PAD)
    z = np.where(near, alpha[r0:r1, c0:c1], 0.0)
    z = np.pad(z, 1)  # zero border so rings touching the crop edge still close
    gen = contour_generator(z=z, line_type=LineType.Separate)
    rings = []
    for line in gen.lines(threshold):
        if len(line) < 4:
            continue
        if not np.allclose(line[0], line[-1]):
            line = np.vstack([line, line[:1]])
        line = simplify_ring(line, simplify)
        # undo the pad, then shift back to full-image coordinates
        rings.append(line + np.array([c0 - 1, r0 - 1]))
    return rings


def rings_to_path_d(rings: list[np.ndarray], offset: float = 0.5) -> str:
    """SVG path data for a set of closed rings
    ---
    Args:
        rings: (N, 2) arrays of (x, y) pixel-centre coordinates
        offset: pixel centre -> SVG coordinate (pixel i spans i..i+1 in the image)
    Returns:
        path "d" string, one M ... Z subpath per ring
    """
    parts = []
    for ring in rings:
        pts = ring[:-1] + offset  # drop the repeated closing point; Z closes it
        coords = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
        parts.append(f"M {coords} Z")
    return " ".join(parts)


# ==============================================================================
# SVG
# ==============================================================================


@dataclass
class SvgLayout:
    width_px: int
    height_px: int
    width_mm: float
    stroke_mm: float
    opacity: float

    @property
    def height_mm(self) -> float:
        return self.width_mm * self.height_px / self.width_px

    @property
    def stroke_px(self) -> float:
        """Stroke width in viewBox (image pixel) units"""
        return self.stroke_mm * self.width_px / self.width_mm


def default_width_mm(width_px: int) -> float:
    """Width Inkscape gives a PNG on import (96 dpi), so mm values match the manual workflow"""
    return width_px * 25.4 / INKSCAPE_DPI


def png_href(png: Path) -> str:
    """Base64 data URI so the SVG is self-contained"""
    return "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode("ascii")


def build_svg(
    protein_png: Path,
    ligand_png: Path,
    paths: list[str],
    layout: SvgLayout,
) -> str:
    """Layered Inkscape SVG: protein (faded) < ligand outlines < ligands
    ---
    Args:
        protein_png: layer1 image (full view)
        ligand_png: layer2 image (ligands only)
        paths: path "d" strings, one per ligand
        layout: sizes, stroke width and protein opacity
    Returns:
        SVG document text
    """
    w, h = layout.width_px, layout.height_px
    outline_style = (
        "fill:#000000;fill-opacity:1;fill-rule:evenodd;"
        f"stroke:#000000;stroke-opacity:1;stroke-width:{layout.stroke_px:.3f};"
        "stroke-linejoin:round;stroke-linecap:round"
    )
    outlines = "\n".join(
        f'    <path id="ligand_{i:02d}" inkscape:label="ligand_{i:02d}" '
        f'style="{outline_style}" d="{d}" />'
        for i, d in enumerate(paths, start=1)
    )

    def image(layer_id: str, png: Path, style: str = "") -> str:
        return (
            f'    <image id="{layer_id}_image" x="0" y="0" width="{w}" height="{h}" '
            f'preserveAspectRatio="none" style="image-rendering:optimizeQuality{style}" '
            f"sodipodi:absref={quoteattr(str(png.resolve()))} "
            f'xlink:href="{png_href(png)}" />'
        )

    return f"""<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<svg xmlns="http://www.w3.org/2000/svg"
     xmlns:xlink="http://www.w3.org/1999/xlink"
     xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"
     xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"
     version="1.1"
     width="{layout.width_mm:.3f}mm" height="{layout.height_mm:.3f}mm"
     viewBox="0 0 {w} {h}">
  <sodipodi:namedview id="namedview" inkscape:document-units="mm" />
  <g id="layer_protein" inkscape:groupmode="layer" inkscape:label="protein" style="opacity:{layout.opacity:g}">
{image("protein", protein_png)}
  </g>
  <g id="layer_outlines" inkscape:groupmode="layer" inkscape:label="outlines">
{outlines}
  </g>
  <g id="layer_ligands" inkscape:groupmode="layer" inkscape:label="ligands">
{image("ligands", ligand_png)}
  </g>
</svg>
"""


def make_ligand_svg(
    protein_png: Path,
    ligand_png: Path,
    out_svg: Path,
    stroke_mm: float = DEFAULT_STROKE_MM,
    width_mm: float | None = None,
    opacity: float = DEFAULT_OPACITY,
    threshold: float = DEFAULT_THRESHOLD,
    min_area: float = DEFAULT_MIN_AREA,
    gap_px: int = DEFAULT_GAP,
    simplify: float = DEFAULT_SIMPLIFY,
) -> tuple[int, SvgLayout]:
    """Trace every ligand in ligand_png and write the layered SVG
    ---
    Args:
        protein_png, ligand_png: the two aligned PNGs
        out_svg: output path
        stroke_mm: outline stroke width in document mm
        width_mm: document width (None = image width at 96 dpi)
        opacity: protein layer opacity
        threshold: alpha edge level (0-1)
        min_area: drop regions below this fraction of the image area
        gap_px: closing radius to join split ligands
        simplify: Douglas-Peucker tolerance in px
    Returns:
        (number of ligands outlined, layout used)
    """
    alpha = load_alpha(ligand_png)
    with Image.open(protein_png) as im:
        if im.size != (alpha.shape[1], alpha.shape[0]):
            raise ValueError(
                f"image sizes differ: {protein_png.name} {im.size} vs "
                f"{ligand_png.name} {(alpha.shape[1], alpha.shape[0])}"
            )
    h, w = alpha.shape
    min_area_px = int(min_area * w * h)
    masks = ligand_regions(alpha, threshold, min_area_px, gap_px)
    paths = [rings_to_path_d(trace_region(alpha, m, threshold, simplify)) for m in masks]
    paths = [d for d in paths if d]
    layout = SvgLayout(
        width_px=w,
        height_px=h,
        width_mm=width_mm or default_width_mm(w),
        stroke_mm=stroke_mm,
        opacity=opacity,
    )
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    out_svg.write_text(build_svg(protein_png, ligand_png, paths, layout))
    return len(paths), layout


# ==============================================================================
# CLI (standalone use)
# ==============================================================================


@dataclass
class Args:
    protein: Path
    ligand: Path
    output: Path
    stroke: float
    width: float | None
    opacity: float
    threshold: float
    min_area: float
    gap: int


def collect_args() -> Args:
    parser = argparse.ArgumentParser(
        formatter_class=argparse.RawDescriptionHelpFormatter, description=__doc__
    )
    parser.add_argument("-p", "--protein", dest="protein", type=Path, metavar="FILE", required=True,
                        help="Protein (layer1) PNG [Required]")
    parser.add_argument("-l", "--ligand", dest="ligand", type=Path, metavar="FILE", required=True,
                        help="Ligand-only (layer2) PNG [Required]")
    parser.add_argument("-o", "--output", dest="output", type=Path, metavar="FILE", required=True,
                        help="Output SVG [Required]")
    parser.add_argument("--stroke", dest="stroke", type=float, metavar="MM", required=False,
                        default=DEFAULT_STROKE_MM, help=f"Outline stroke width in mm [Default: {DEFAULT_STROKE_MM}]")
    parser.add_argument("--width", dest="width", type=float, metavar="MM", required=False, default=None,
                        help="Document width in mm [Default: image width at 96 dpi]")
    parser.add_argument("--opacity", dest="opacity", type=float, metavar="F", required=False,
                        default=DEFAULT_OPACITY, help=f"Protein layer opacity [Default: {DEFAULT_OPACITY}]")
    parser.add_argument("--threshold", dest="threshold", type=float, metavar="F", required=False,
                        default=DEFAULT_THRESHOLD, help=f"Alpha edge level 0-1 [Default: {DEFAULT_THRESHOLD}]")
    parser.add_argument("--min-area", dest="min_area", type=float, metavar="F", required=False,
                        default=DEFAULT_MIN_AREA,
                        help=f"Drop regions below this fraction of the image area [Default: {DEFAULT_MIN_AREA}]")
    parser.add_argument("--gap", dest="gap", type=int, metavar="PX", required=False, default=DEFAULT_GAP,
                        help=f"Join ligand pieces closer than ~2x this many px [Default: {DEFAULT_GAP}]")
    return Args(**vars(parser.parse_args()))


def main() -> int:
    """Workflow:
    ---
    main
     ├── collect_args
     └── make_ligand_svg
    """
    args = collect_args()
    n, layout = make_ligand_svg(
        args.protein, args.ligand, args.output,
        stroke_mm=args.stroke, width_mm=args.width, opacity=args.opacity,
        threshold=args.threshold, min_area=args.min_area, gap_px=args.gap,
    )
    print(f"{n} ligands outlined -> {args.output} "
          f"({layout.width_px}x{layout.height_px} px, {layout.width_mm:.0f}x{layout.height_mm:.0f} mm)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
