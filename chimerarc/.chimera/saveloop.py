#!/usr/bin/env python3
"""
Save one print-sized, trimmed PNG per open model (via save_png.py)

Input:
    - The open ChimeraX models
    - save_png.py next to this script (provides quicksave())
Output (in OUTDIR):
    - {model_id}_{model_name}.png    one per model (overwritten on re-runs),
                                     sized like `qsave` (PRINT_WIDTH mm at DPI)

Usage (ChimeraX command line):
    open ~/Documents/chimerax_scripts/saveloop.py
"""

import importlib.util
import sys
from pathlib import Path

from chimerax.core.commands import run
from chimerax.core.errors import UserError

# ==============================================================================
# Config
# ==============================================================================

OUTDIR = Path.home() / "Pictures" / "ChimeraX"
PRINT_WIDTH = 180.0  # mm
DPI = 600

# ChimeraX `open script.py` sets __file__; fall back to the repo location
SCRIPT_DIR = Path(globals().get("__file__", Path.home() / "Documents/chimerax_scripts/x")).resolve().parent


def _load_sibling(stem: str):
    """Import a sibling script as a module (without running its ChimeraX command)"""
    name = f"_saveloop_{stem}"
    path = SCRIPT_DIR / f"{stem}.py"
    if not path.exists():
        raise UserError(f"saveloop: {path} not found (needed next to this script)")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


qs = _load_sibling("save_png")  # defines quicksave() (the `qsave` command)

# ==============================================================================
# Loop
# ==============================================================================

OUTDIR.mkdir(parents=True, exist_ok=True)
# top-level models only (#1, #2, ...): submodels such as #1.1 metal
# coordination bonds are saved with their parent, not as separate images
models = [m for m in session.models.list() if len(m.id) == 1]
shown_before = [(m, m.display) for m in models]

try:
    for model in models:
        model_id = model.id_string  # e.g. "1", "2"
        model_name = model.name  # e.g. "GCF_000006945"

        # Show just this model: only top-level models are toggled, so each
        # model's submodels (pseudobonds, labels, ...) keep their own on/off state
        for m in models:
            m.display = m is model

        # Focus view on this model
        # run(session, f"view #{model_id}")

        try:
            qs.quicksave(
                session,
                print_width=PRINT_WIDTH,
                dpi=DPI,
                path=OUTDIR / f"{model_id}_{model_name}.png",
            )
        except UserError as e:
            session.logger.warning(f"saveloop: skipped #{model_id} {model_name}: {e}")
finally:
    # restore what was shown before, rather than showing everything
    for m, disp in shown_before:
        if not m.deleted:
            m.display = disp
