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
    n = re.sub("[^\w.-]+", "_", Path(m.name).stem)
    if n not in names:
        names.append(n)

suffix = "_" + "+".join(names) if names else ""
fname1 = outdir / f"{datetime.now():%Y-%m-%d_%H-%M-%S}_layer1_{suffix}.png"
fname2 = outdir / f"{datetime.now():%Y-%m-%d_%H-%M-%S}_layer2_{suffix}.png"

# lower pixelSize = higher res
# high pixelSize = lower res
# pixelSize 0.02 is very high res
# pixelSize 0.1 is good for quick saves
pixelsize = 0.08
run(
    session,
    f'save "{fname1}" pixelSize {pixelsize} transparentBackground true supersample 5;',
)
run(
    session,
    "sel protein; hide sel a,c; set sil f;",
)
run(
    session,
    f'save "{fname2}" pixelSize {pixelsize} transparentBackground true supersample 5;',
)
run(
    session,
    "sel protein; show sel c; set sil t; ~sel",
)
