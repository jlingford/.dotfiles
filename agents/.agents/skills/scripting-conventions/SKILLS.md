---
name: scripting-conventions
description: Preferences for structuring python scripts
---

# AGENTS.md — Coding & Scripting Guide for `structbio_scripts`

This repository is a collection of standalone structural-bioinformatics and comparative-genomics CLI scripts (AlphaFold3 / OpenFold3 / Boltz / Protenix, GlobDB genomic-context extraction, Spacedust, HMMER, USalign, and publication-quality plotting). Follow these conventions so new and edited scripts match the existing codebase.

---

## 1. Repository Layout & Naming

- `scripts/` — flat namespace of standalone executable CLI scripts, named `<tool_or_domain>_<action>.py` (e.g., `af3_*`, `of3_*`, `protenix_*`, `boltz_*`, `a3m_*`, `gbk_*`, `globdb_*`, `spacedust_*`, `hmm*`, `cif_*`), plus shared helpers (`*_common.py`, e.g., `scripts/spacedust_common.py`, `scripts/plot_scale_common.py`).
- `scripts/plotting/` — place all **new** standalone plotting scripts here (and any paired `.R` drawing scripts, e.g., `phylo_plot_ggtree.py` + `phylo_plot_ggtree.R`). Older plotting scripts still live directly in `scripts/`; leave them in place unless asked to move them.
- `scripts/constants/` — shared configuration files. Prefer **TOML** (`annotation_groups.toml`, `af3_config.toml`, read via stdlib `tomllib`) over legacy Python constant modules (`nife_hmm_codes.py`, etc.).
- `auxfiles/` — bundled assets (`arial.ttf`, `Arial Bold.ttf`, `gtdb_phylum_colours.tsv`, GlobDB taxonomy tables, HydDB HMM DBs). Always resolve paths relative to `Path(__file__).resolve().parent`; never hardcode `/home/...` paths.
- `scripts/.bak/` and `junk/` — archived/scratch code. **Never** edit files there, **never** treat them as style references, and **never** create `.bak` copies yourself (rely on git history).
- `README.md` — workflow overview and script TODO list.
- Every standalone script must have an appropriate shebang (`#!/usr/bin/env python3`, `#!/usr/bin/env bash`, `#!/usr/bin/env Rscript`) and executable permissions (`chmod +x`).

---

## 2. Environment & Preferred Imports

- **Python environment**: Detect and use the currently active environment (`python3` / `$CONDA_PREFIX` / `$VIRTUAL_ENV`). If no project environment is active, search for a conda/micromamba environment named `structbio_env` or `simple_plots` (see `environment.yml`).
- **Python version**: Targets Python 3.14 (`environment.yml`). Use modern PEP 604 unions and built-in generics directly (`Path | None`, `list[str]`, `dict[str, Any]`, `tuple[str, ...]`). Do not add `from __future__ import annotations` or `typing.List`/`Dict`/`Tuple`.
- **Preferred libraries**:
  - **CLI**: `argparse` (stdlib). Do not introduce `click` or `typer`.
  - **Paths**: `pathlib.Path` everywhere. Avoid `os.path` except `os.path.commonpath` or `os.sched_getaffinity`.
  - **Tabular / Parquet**: `polars as pl` (preferred for TSV/CSV/Parquet, lazy scans, schema checks). Use `pandas` only when an API requires it (e.g., `seaborn.clustermap`), and stdlib `csv` for simple streaming TSV output.
  - **JSON / TOML**: stdlib `json` and `tomllib`. For large AF3 JSONs, support an optional `orjson` fast-path (`try: import orjson ... except ImportError: orjson = None`).
  - **Structural / Bioinformatics**:
    - mmCIF / coordinates: `gemmi` (preferred for modern `.cif` parsing, e.g., `scripts/cif_to_af3json.py`).
    - GenBank / Phylo / general sequence I/O: `Bio` (`SeqIO`, `Phylo`). For hot-path FASTA-only loops, a minimal built-in FASTA parser is acceptable to avoid Biopython overhead (`scripts/af3_faa2json_hpc.py`).
    - HMM search/scan: `pyhmmer` (`scripts/hmm_to_suqseq.py`).
    - Networks / clustering / stats: `igraph`, `scipy`, `numpy`.
  - **Plotting**: `matplotlib` (with `mpl.use("Agg")`) + `seaborn`. Use `Rscript` (`ggtree`/`ggtreeExtra`) only when an R package is strictly better (see Section 7).
  - **Concurrency**: `concurrent.futures.ProcessPoolExecutor` + `functools.partial`.
  - **Logging**: stdlib `logging`. Do not introduce `rich` or `loguru`; avoid `tqdm` in HPC/parallel scripts.

---

## 3. Standard Python Script Anatomy

Organize standalone Python scripts top-to-bottom in this exact order:

1. `#!/usr/bin/env python3`
2. **Module docstring** (passed directly to `argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)`):
   - One-line summary
   - `Input:`, `Output:`, `Purpose:`, and (if external binaries/scripts are needed) `Prerequisites:`
   - ANSI red-bold `\033[1m\033[31mWARNING:\033[0m` and `\033[1m\033[31mTip:\033[0m` blocks (include a GNU `parallel` example when single-file scripts are meant to scale in batches)
3. `# TODO:` checklist comment directly below the docstring
4. **Imports**: stdlib first, then third-party, then local (`constants.*`, `*_common`)
5. **Section banners** (`# ==============================================================================`):
   - `Global config` — `logging.basicConfig`, `logger = logging.getLogger(__name__)`, typed `UPPER_CASE` constants, compiled regexes, and (for plots) fonts/aesthetics
   - `CLI args` — `@dataclass class Args` + `collect_args() -> Args` unpacking via `Args(**vars(parser.parse_args()))` + post-parse validation
   - `Data containers` (optional) — `@dataclass(frozen=True)`, `NamedTuple`, or `Protocol`
   - `Utils` — `open_gz`, filename/suffix helpers, `default_cpu`
   - `Core functions`
   - `Main` — `def main() -> int:` (or `None`) with an ASCII `Workflow:` call-tree docstring and elapsed wall-clock timer
   - `if __name__ == "__main__": sys.exit(main())`

### Minimal Python Script Skeleton

```python
#!/usr/bin/env python3
"""
One-line summary of what this script does

Input:
    - ...
Output:
    - ...
Purpose:
    - ...

\033[1m\033[31mWARNING:\033[0m
    - ...
\033[1m\033[31mTip:\033[0m
    script_name.py -i input.tsv -o outdir/
"""
# TODO:
# - [ ] ...

from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import TextIO
import argparse
import gzip
import logging
import os
import sys
import time


# ==============================================================================
# Global config
# ==============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


# ==============================================================================
# CLI args
# ==============================================================================
@dataclass
class Args:
    infile: Path
    outdir: Path | None
    cpu: int
    force: bool


def default_cpu() -> int:
    """CPUs this process may use (respects SLURM/cgroup affinity)."""
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def collect_args() -> Args:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    inopts = parser.add_argument_group("Main input options")
    inopts.add_argument(
        "-i", "--infile",
        dest="infile", type=Path, metavar="FILE", required=True,
        help="Input file (.gz ok) [Required]",
    )  # fmt: skip
    inopts.add_argument(
        "-o", "--outdir",
        dest="outdir", type=Path, metavar="DIR", required=False, default=None,
        help="Output directory [Optional][Default: parent dir of input]",
    )  # fmt: skip
    inopts.add_argument(
        "-f", "--force",
        dest="force", action="store_true", required=False, default=False,
        help="Overwrite existing outputs / rebuild caches [Default: False]",
    )  # fmt: skip

    paropts = parser.add_argument_group("Parallel processing options")
    paropts.add_argument(
        "-C", "--cpu",
        dest="cpu", type=int, metavar="N", required=False, default=default_cpu(),
        help="Worker processes [Default: all available CPUs]",
    )  # fmt: skip

    args = Args(**vars(parser.parse_args()))
    if not args.infile.is_file():
        parser.error(f"--infile does not exist: {args.infile}")
    if args.cpu < 1:
        parser.error("--cpu must be >= 1")
    if args.outdir is None:
        args.outdir = args.infile.parent
    return args


# ==============================================================================
# Utils
# ==============================================================================
def open_gz(file: Path) -> TextIO:
    """Open a text file, transparently handling .gz files."""
    if file.suffix == ".gz":
        return gzip.open(file, "rt")
    return open(file, "r")


# ==============================================================================
# Main
# ==============================================================================
def main() -> int:
    """Workflow:
    ---
    main
     ├── collect_args
     └── ...
    """
    start = time.perf_counter()
    args = collect_args()
    ...
    elapsed = timedelta(seconds=round(time.perf_counter() - start))
    logger.info(f"FINISHED in {elapsed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

---

## 4. CLI & Safety Conventions

- **Long flag casing**: Use **kebab-case** for all new scripts (`--skip-existing`, `--pae-cutoff`, `--colour-map`); `argparse` maps these to `snake_case` attributes on `Args`. When editing existing scripts, keep their existing CLI flag names for backwards compatibility.
- **Standard flag vocabulary**:
  - Input modes: `-i/--infile` (single file), `-d/--indir` (directory), `-l/--filelist` (file of paths; support `-` for stdin when appropriate). Combine multiple modes with `add_mutually_exclusive_group(required=True)`.
  - Output: `-o/--outdir` (or `-o/--outprefix` for plotting), `-f/--force`, `--skip-existing`.
  - Parallelism: `-C/--cpu` (default `default_cpu()`).
  - Plotting: `-D/--dpi` (default `300`), `--svg`, `--pdf`.
- **Help strings**: Group flags with `parser.add_argument_group(...)`, set `metavar`, and end help strings with `[Required]` or `[Optional][Default: ...]`.
- **Safe-by-default I/O**:
  - Do not silently overwrite existing outputs unless `-f/--force` is set; either exit via `parser.error(...)` or skip with a clear log/warning message.
  - In batch scripts, detect output-path collisions up front before writing anything (`scripts/af3_faa2json_hpc.py`).
  - Transparently accept `.gz` inputs via `open_gz(file: Path)` (and write `.gz` when an output filename ends in `.gz`).
  - Create output directories with `mkdir(parents=True, exist_ok=True)`.

---

## 5. Docstrings, Comments, and Code Style

- **Function docstrings**: Put a `---` line between the summary and Google-style `Args:` / `Returns:` / `Raises:` sections:
  ```python
  def parse_record(path: Path) -> Record:
      """Short description of what this function does.
      ---
      Args:
          path (Path): input file path

      Returns:
          Record: parsed record
      """
  ```
- **`main()` docstring**: Include an ASCII `Workflow:` call tree summarizing top-level orchestration.
- **Inline comment tags**: Use `NOTE:` for non-obvious design rationale/invariants and `WARN:` for subtle pitfalls, format quirks, or hardcoded lists.
- **Sub-section dividers**: Inside long functions or `Global config`, use `############# step name ###################` or `###### group name ######`.
- **Formatting**: `# fmt: skip` is acceptable on intentionally compact `add_argument(...)` or constant lists.
- **Spelling**: British English (`colour`, `normalised`, `serialise`) is common in prose, comments, and custom identifiers, while Matplotlib/Seaborn kwargs stay American (`color`, `edgecolor`). Match surrounding file spelling when editing an existing script.

---

## 6. HPC, Performance, and Caching Patterns

- **SLURM/cgroup-aware CPUs**: Always derive default worker counts from `os.sched_getaffinity(0)` rather than `os.cpu_count()` so HPC jobs don't oversubscribe cores.
- **Fast directory traversal**: When recursively scanning large/Lustre directories, prefer `fd` (when `shutil.which("fd")` is available) with a `Path.rglob` / `find` fallback (`scripts/af3_summary_table.py`, `scripts/af3_faa2json_hpc.py`).
- **Cache-then-plot / cache-then-analyze**: For expensive inputs (large Parquets, USalign runs, Spacedust TSVs, AF3 trees), cache the extracted intermediate (`<outprefix>_data.parquet`, `.npy`/`.csv`, `intermediate_files/`, or JSON config) and reuse it automatically unless the source input is newer or `-f/--force` is passed.
- **Standalone vs. shared modules**: Keep scripts self-contained so they can be run directly from `PATH` or GNU `parallel`. Only extract a `*_common.py` module when 2+ scripts must stay strictly synchronized on parsing/geometry (`scripts/spacedust_common.py`, `scripts/plot_scale_common.py`), using `typing.Protocol` for shared `Args` interfaces.

---

## 7. Publication Plotting Conventions (Matplotlib & R)

- **Location**: Place new standalone plotting scripts in `scripts/plotting/`.
- **Headless backend & fonts** (resolve `auxfiles/` as `../../auxfiles` from `scripts/plotting/` or `../auxfiles` from `scripts/`):
  ```python
  import matplotlib as mpl
  mpl.use("Agg")
  from matplotlib import rcParams
  import matplotlib.font_manager as fm
  import matplotlib.pyplot as plt

  SCRIPT_DIR = Path(__file__).resolve().parent
  for _font in (
      SCRIPT_DIR / "../../auxfiles/arial.ttf",
      SCRIPT_DIR / "../../auxfiles/Arial Bold.ttf",
  ):
      if _font.is_file():
          fm.fontManager.addfont(_font)
  rcParams["font.sans-serif"] = "Arial"
  rcParams["font.family"] = "Arial"
  rcParams["font.size"] = FONT_SIZE
  rcParams["mathtext.default"] = "regular"
  rcParams["svg.fonttype"] = "none"  # keep <text> editable in Inkscape/Illustrator
  rcParams["pdf.fonttype"] = 42      # embed TrueType fonts
  ```
- **Tunable constants at top of file**: Put figure dimensions (inches), font sizes, line widths, and hex colours in `# Global config` so aesthetics can be adjusted in one place.
- **Output formats**: Always save `.png` at `-D/--dpi` (default `300`, `bbox_inches="tight"`). Save `.svg` and `.pdf` only when `--svg` / `--pdf` are passed. Skip existing output formats unless `-f/--force`.
- **Physical-unit layouts**: For multi-panel grids and genomic tracks, place axes in absolute inches via `fig.add_axes(...)` (or `scripts/plot_scale_common.py`) so panels remain directly comparable across figures (`scripts/plotting/af3_ipsae_grid.py`, `scripts/af3_confidence_plots.py`).
- **Colour palettes**: Reuse domain colours where relevant — AF3 pLDDT bins (`#0053D6`, `#65CBF3`, `#FFDB13`, `#FF7D45`), Catppuccin Latte accents (`#179299`, `#04a5e5`, `#f9e2af`, `#cba6f7` in `scripts/constants/annotation_groups.toml`), and `auxfiles/gtdb_phylum_colours.tsv`.
- **Python-prep + R-draw split**: When using R (`ggtree`/`ggtreeExtra`), do all data prep, filtering, top-N lumping, and colour assignment in Python, write `<prefix>_config.json` + `<prefix>_plotdata.tsv.gz` + `<prefix>_colours.tsv`, and call a standalone `.R` script that can also be re-run directly via `Rscript <script>.R <config.json>` (`scripts/plotting/phylo_plot_ggtree.py` + `scripts/plotting/phylo_plot_ggtree.R`). Set `SVG_FIX_TEXT_SIZE <- FALSE` when exporting via `svglite` so SVG text remains editable.

---

## 8. Bash Script Conventions (`scripts/*.sh`)

Follow the structure of `scripts/spacedust_run_allvsall.sh` and `scripts/globdb_filter_genomic_contexts.sh`:

- Start with `#!/usr/bin/env bash` and `set -euo pipefail`.
- Include a `####...` box header with `AUTHOR`, `DESC`, and `USAGE`.
- Use `# ---- <section> ----` dividers (`main params`, `cli stuff`, `sanity checks`, `helper functions`).
- Define a `usage="..."` string (with `USAGE`, `DESCRIPTION`, `OPTIONS`, `REQUIRES`, `EXAMPLE USAGE`), print it on `$# -eq 0` or `-h`, and parse flags with `while getopts ...`.
- Validate up front: required args non-empty, files exist (`-f`) and non-empty (`-s`), numeric args regex-checked, and `command -v <tool> &>/dev/null` checks with install hints for every binary and companion script.
- Use a timestamped logger: `log() { echo "[$(date '+%H:%M:%S')] [INFO] $*"; }`.

---

## 9. Domain-Specific Gotchas

- **AF3 local vs. AlphaFold Server**:
  - Local/Docker AF3 uses `dialect="alphafold3"`, `version=4`, a single job dict, chain `id: ["A", "B"]`, and `seed-<s>_sample-<i>/` subdirectories.
  - AlphaFold Server uses `dialect="alphafoldserver"`, `version=3`, a JSON list of job dicts, `count: N`, and `fold_<n>_model_<i>.*` where `model_0` is the **best-ranked** sample (not diffusion sample 0).
- **GlobDB & GenBank**:
  - Target gene IDs follow `<genome_id>___<gene_num>`.
  - COG annotation source names vary by GlobDB release (e.g., `COG20_FUNCTION` vs. `COG24_FUNCTION`) — parameterize via CLI flags rather than hardcoding.
  - Treat GenBank qualifier values `"None"`, `"."`, and `""` as missing (`None`).
  - Strip Pfam version suffixes before matching (`PF00374.23` -> `PF00374`).
  - Suppress `BiopythonWarning` in batch GenBank scripts so stdout/stderr stays readable.
- **OpenFold3 / Boltz / ColabFold MSAs**:
  - Preserve tool-specific A3M header delimiters for species-ID pairing (e.g., OF3 `>id|||TAXID||`).
  - UniRef100-to-TaxID `.npz` maps can require ~30 GB RAM; note heavy memory requirements in the module `WARNING:` block.

---

## 10. Verification Checklist

Before finishing any new or modified script:

1. Ensure executable bit is set (`chmod +x <script>`).
2. Syntax-check: `python3 -m py_compile <script>` (or `bash -n <script>` for Bash).
3. Run `<script> --help` in the active environment (or `structbio_env` / `simple_plots`) to verify imports resolve and the formatted docstring renders cleanly.
4. Run a lightweight smoke test on synthetic or small sample data in `/tmp` (testing `--svg`/`--pdf` and `-f/--force` / cache-reuse paths where applicable), and leave no temporary files in the repository.
