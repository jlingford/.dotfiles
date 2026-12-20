"""Export the protein sequence of every selected chain to one FASTA file.

Run inside ChimeraX:
    runscript ~/.chimera/export_faa.py            # writes to ~/Downloads
    runscript ~/.chimera/export_faa.py /some/dir  # writes to another folder

A chain counts as selected if any of its atoms are selected; its whole
sequence is written (including residues missing from the model, where the
file records them). File name: <date>_<time>_<model names>.faa
"""

import re
import sys
from datetime import datetime
from pathlib import Path

from chimerax.atomic import Residue, selected_atoms

DEFAULT_OUTDIR = Path.home() / "Downloads"


def safe_name(name):
    """Model name -> filename-safe text (same rule as save_png.py)."""
    return re.sub(r"[^\w.-]+", "_", Path(name).stem, flags=re.ASCII).strip("_")


def is_protein(chain):
    return any(r.polymer_type == Residue.PT_AMINO for r in chain.existing_residues)


def selected_protein_chains(session):
    chains = {}
    for r in selected_atoms(session).unique_residues:
        c = r.chain
        if c is not None and is_protein(c):
            chains[(c.structure.id, c.chain_id)] = c
    # model id order, then chain id order
    return [chains[k] for k in sorted(chains)]


def main(session):
    outdir = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else DEFAULT_OUTDIR
    chains = selected_protein_chains(session)
    if not chains:
        session.logger.warning("export_faa: no protein chains selected")
        return

    names = []
    for c in chains:
        n = safe_name(c.structure.name)
        if n and n not in names:
            names.append(n)
    suffix = "_" + "__".join(names) if names else ""

    outdir.mkdir(parents=True, exist_ok=True)
    fname = outdir / f"{datetime.now():%Y-%m-%d_%H-%M-%S}{suffix}.faa"

    with open(fname, "w") as fh:
        for c in chains:
            seq = c.characters.replace("-", "").replace("?", "X")
            header = f"{safe_name(c.structure.name)}_{c.chain_id} #{c.structure.id_string}/{c.chain_id}"
            fh.write(f">{header}\n")
            for i in range(0, len(seq), 60):
                fh.write(seq[i : i + 60] + "\n")

    session.logger.info(f"export_faa: wrote {len(chains)} chain(s) to {fname}")


main(session)  # noqa: F821  (session is provided by runscript)
