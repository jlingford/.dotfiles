import re
from datetime import datetime
from pathlib import Path
from chimerax.atomic import AtomicStructure
from chimerax.core.commands import run

outdir = Path.home() / "Pictures" / "ChimeraX"
outdir.mkdir(parents=True, exist_ok=True)

# visible atomic structures
shown = [m for m in session.models.list(type=AtomicStructure) if m.visible]

# unique names
names = []
for m in shown:
    n = re.sub(r"[^\w.-]+", "_", Path(m.name).stem)
    if n not in names:
        names.append(n)

suffix = "_" + "+".join(names) if names else ""
stamp = f"{datetime.now():%Y-%m-%d_%H-%M-%S}"
fname1 = outdir / f"{stamp}_layer1{suffix}.png"
fname2 = outdir / f"{stamp}_layer2{suffix}.png"

# lower pixelSize = higher res; 0.02 very high, 0.1 quick saves
pixelsize = 0.05
save_opts = f"pixelSize {pixelsize} transparentBackground true supersample 5"

# --- snapshot the state we're about to change ---
structs = session.models.list(type=AtomicStructure)
saved = [
    (m, m.atoms.displays.copy(), m.residues.ribbon_displays.copy()) for m in structs
]
sil_on = session.main_view.silhouette.enabled

try:
    run(session, f'save "{fname1}" {save_opts}')
    run(session, "hide protein target ac; graphics silhouettes false")
    run(session, f'save "{fname2}" {save_opts}')
finally:
    # --- restore exactly what was there before ---
    for m, atom_disp, ribbon_disp in saved:
        if m.deleted:
            continue
        m.atoms.displays = atom_disp
        m.residues.ribbon_displays = ribbon_disp
    session.main_view.silhouette.enabled = sil_on
