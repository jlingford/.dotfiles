# HPC Agent Instructions (`hpc_base` on Monash M3)

This repository contains SLURM/bash bioinformatics and structural biology scripts, configs, and pipeline docs synced via **git** (`git@github.com:jlingford/hpc_base.git`) between James's local Linux workstation and the **Monash MASSIVE M3** HPC cluster.

## 1. Repository Model & Local ↔ M3 Sync

- **Code via git, data via manual `rsync`:** Git tracks `scripts/`, `util/`, `envs/`, `.dotfiles/`, `docs/`, `pipelines/`, `.agents/`, and small `.auxfiles/` metadata/fonts. Bulk data lives in git-ignored sibling project dirs (`NiFeAtlas/`, `PyroHyd/`, `HydDBv2_project/`, `project*/*`) plus `.containers/`, `.weights/`, `.cache/`, `.tmp/`, `.micromamba/`, `logs/`, `.agy_rc/`, and `.claude_rc/`.
- **Never force-add data to git:** Never `git add -f` data outputs, logs, `.sif` containers, weights (`*.zst`, `*.gguf`), or large binaries. Always check `git status` before committing.
- **No autonomous `rsync`:** Agents **do not have permission to run `rsync`** (also denied in `util/agy_hpc_settings.json`). When data must move between workstation and M3, suggest an exact `rsync` command for James to run manually.
- **Adding new project or stage dirs:** Ensure new top-level project dirs are ignored in `.gitignore` (unless matching `project*/*`) and commit only `.gitkeep` skeletons so a fresh clone recreates the layout without data.
- **Local vs. M3 awareness:**
  - **On James's workstation:** M3 paths (`/home/jamesl/rp24_scratch2/jamesl`, `/fs04/...`), SLURM binaries, `.sif` images, and cluster DBs do not exist. Author scripts, run `bash -n`, and unit-test on small mock data locally; James pulls via git on M3.
  - **On M3 (e.g., `agy_rc`):** Commit/push script changes cleanly (on a branch unless approved for `main`) so M3 does not drift from the laptop repo.

## 2. Monash M3 Cluster Specs & Path Map

- **Account & email:** `--account=rp24`, `--mail-user=james.lingford@monash.edu`, `--mail-type=BEGIN,END,FAIL,TIME_OUT` (or `FAIL` for short utility jobs).
- **Partitions & observed caps:**

| Partition | QoS | Max Walltime | Typical / Max Shape | Primary Use |
| --- | --- | --- | --- | --- |
| `genomics` | `--qos=genomics` | `4:00:00` | up to `48 CPUs`, `367GB` RAM | Standard CPU jobs, clustering, scoring, templates |
| `genomicsb` | `--qos=genomicsbq` | `7-00:00:00` | up to `48 CPUs`, `800GB`–`1TB` RAM | Long CPU jobs, AlphaFast MSA (`48c/800G`), ColabFold (`12c/800G`, `m3v*` faster than `m3k*`), IQ-TREE (`12c/120G`), `agy_rc`/`claude_rc` (`2c/8G`) |
| `gpu` | *(none)* | `7-00:00:00` | `gpu:L40S:1` (`8c/40G`), `gpu:A100:1` (`16c/80G`), `gpu:H100:2` (`18c/80G`) | Boltz & ProstT5 3Di (`L40S`), AF3 PyTorch/JAX loops (`A100`), very-large AF3 (`H100:2`) |
| `bdi` | `--qos=bdiq` | — | `gpu:A100:1` (`12c/60G`) | Legacy/alternate GPU partition |

- **Cluster restrictions:**
  - **1,000-job SLURM queue cap:** Never submit >1,000 individual jobs at once; use job arrays (`--array=0-N%K`) or chunked launchers (`CHUNKSIZE=500`).
  - **Tight `$HOME` quota vs. group-writable `rp24` scratch:** Keep outputs, caches (`.cache`), temp files (`.tmp`), micromamba (`.micromamba`), and bulky agent state under `$REPO_ROOT`. Keep OAuth tokens private in `~/.gemini` (`chmod 700`), and set `chmod 700` / `chmod go-w` on private scratch dirs (`.agy_rc/`, `.claude_rc/`, `claude-science-work/`).
  - **No compute-node runtime downloads / keyring / `mlock`:** Rely on pre-staged DBs, `.sif` images, and envs; `vmtouch -l` cannot pin RAM; keep `AGY_CLI_DISABLE_AUTO_UPDATE=true` exported to avoid `$HOME` lock races.
- **Key M3 paths:**

| Role | Path on M3 |
| --- | --- |
| Repo root (`REPO_ROOT`) | `/home/jamesl/rp24_scratch2/jamesl` → `/fs04/scratch2/rp24/jamesl` |
| Companion tools on `PATH` | `/home/jamesl/rp24_scratch2/jamesl2/structbio_scripts/scripts` (+ `plotting/`), `.../CombFold_fork/scripts`, `.../ctxclust/.venv/bin/ctxclust` |
| Hidden infra dirs | `$REPO_ROOT/.containers`, `.weights`, `.auxfiles`, `.cache`, `.tmp`, `.micromamba` |
| GlobDB r232 | `/home/jamesl/rp24_scratch/Database/GlobDB_r232/` (`globdb_r232_protein_fasta`, `index/globdb_index.pkl`, `globdb_r232_genome_3Di`) |
| AlphaFast DBs | `/fs04/scratch2/rp24/oldscratch/Database/alphafast_DB` (`mmseqs/*_padded`, `mmcif_files/`) |
| ColabFold / Foldseek DBs | `/home/jamesl/rp24_scratch/Database/AF2-db/ColabFoldDB_August2026`, `.../Database/FoldSeek/{GPU_DATABASES,ProstT5}` |

## 3. Runtime Environments, Containers & Python

- **Login-shell bootstrap (`#!/bin/bash -l`):** Canonical `.sbatch` scripts rely on `#!/bin/bash -l` (`.bash_profile` → `.dotfiles/bash/.bashrc`), which loads `module load miniforge3`, sources `util/config.sh` and `util/functions.sh`, sets `APPTAINER_CACHEDIR` (`.cache`), `APPTAINER_TMPDIR` (`.tmp`), `APPTAINER_BINDPATH="/scratch2,/fs04"`, and puts `util/`, `scripts/`, `structbio_scripts/scripts/`, and `CombFold_fork/scripts/` on `PATH`.
- **Conda / micromamba envs** (in `$REPO_ROOT/.micromamba/envs/`, specs in `envs/*.yml`): `base_env` (Python 3.14, mmseqs2 `18.8cc5c`, foldseek `10-941cd33`, hmmer, diamond, fd, rg, parallel, polars, gemmi, seqkit), `phylo_tools`, `colabfoldsearch_env`, `combfold_env`, `lmi4boltz_env`. Wrap `conda activate` with `set +u; conda activate <env>; set -u` if an activation hook touches unset variables.
- **Python conventions:** **Prefer Polars (`polars`) over Pandas (`pandas`)** for tabular data processing. Note that `base_env` runs Python 3.14 where `ProcessPoolExecutor` under forkserver has crashed with `ConnectionResetError`—test multiprocessing on M3 before production runs.
- **Apptainer rules:** Use `--cleanenv` and explicit `--bind ...:ro` for weights, DBs, inputs, and patches; pass `--nv` **only** on GPU jobs (never on CPU jobs). Stage inputs via hard links or copies rather than symlinks pointing outside bind mounts. Pass container env vars via `--env` or `APPTAINERENV_*`. Note weight-dir difference: AF3 PyTorch (`af3_torch.sif`) expects `.weights/af3/p2` (dir holding `.bin.zst`), whereas AF3 JAX (`af3_jax.sif`) expects `.weights/af3` (parent containing `p2/`).

## 4. Scripting Style & Conventions

- **Naming & layout:** Flat `scripts/` directory named `<tool>_<action>.sbatch` (standalone helper `.sh` scripts use `#!/usr/bin/env bash`; numbered `01_..04_` are tiered AF3 loops; `scripts/.bak/` and `scripts/.old/` are archival—do not target them). Generate new boilerplate with `util/touch_sbatch.sh [--l4|--a1|--genb] JOB_NAME [DESC]`.
- **Canonical `.sbatch` structure:**
  1. `#SBATCH` block with `--output=logs/%x.%j.out` and `--error=logs/%x.%j.err` (arrays: `%x.%A_%a.{out,err}`) + Usage/Description header.
  2. `# ---- Env ----`: `set -euo pipefail` (or `set -Eeuo pipefail` with `ERR` traps) and `conda activate <env>` if needed.
  3. `# ---- Logging ----`: `echo "Running on node: ${SLURM_JOB_NODELIST:-local}"`, `cat "$0"` (archives the exact submitted script in `.out`), and `trap_errors` (with fallback definition if not sourced).
  4. `# ---- Params ----`: absolute paths, `# WARN:` / `# TIP:` / `# NOTE:` annotations, non-breaking overrides (`VAR="${VAR:-default}"`), and required positional guards (`${1:?usage: ...}`). Never break defaults of shared scripts.
  5. `# ---- Preflight ----`: check inputs/DBs/containers/checksums, refuse to overwrite non-empty output dirs, and support `DRY_RUN=1` where useful.
  6. `# ---- Main script ----`: bind thread flags to `${SLURM_CPUS_PER_TASK}` (never hardcode core counts), isolate temp dirs via `mktemp -d "${REPO_ROOT}/.tmp/..."` with `trap 'rm -rf "$workdir"' EXIT`, write atomically (`.tmp` → `mv`), and make production scripts resumable (`.done` markers, skipping existing `*_ranking_scores.csv` / `*.3di.gz`, moving half-written dirs to `_incomplete/`).
- **Bash hygiene:**
  - Always run `bash -n <script>` after editing any `.sbatch` or `.sh` script before submitting.
  - Under `set -e`, never use `((count++))` when `count=0` (evaluates to 0 → exit 1); use `count=$((count + 1))`.
  - SLURM opens `logs/%x.%j.{out,err}` *before* the script starts—ensure `$REPO_ROOT/logs/` exists and submit from `$REPO_ROOT` (or with `--chdir="$REPO_ROOT"`).

## 5. Data Safety & Known Cluster / Tool Gotchas

- **Destructive-operation rules** (learned from `docs/incident_2026-12-21_msa_loss.md`):
  - **Never use `rm -r`** to remove directories expected to be empty—use `rmdir`, which aborts safely if files remain.
  - **Verify counts** before and after any flatten/move step and abort on mismatch.
  - **Never mutate the sole copy** of expensive compute outputs in place—create a hard-link snapshot (zero extra disk on same filesystem) first.
- **Hidden self-chaining hazard:** Always run `grep 'sbatch ' scripts/<script>` before adding `--dependency` behind a script. Specifically:
  - `alphafast_msa_cpu-patched.sbatch` self-submits `alphafast_templates_cpu.sbatch`, and `alphafast_templates_cpu.sbatch` self-submits `split_af3jsons_by_tokens.sbatch` (gated by `CHAIN_NEXT=0` on M3-patched versions). Never double-chain them.
  - `agy_remote_control.sbatch` and `claude_remote_control.sbatch` self-chain 7-day successors; stop cleanly with `touch .agy_rc/STOP` (or `.claude_rc/STOP`) before cancelling.
- **Lustre `fs04` hot/cold storage tiering** (`docs/colabfold_search_lustre_issues.md`): `fs04` demotes idle files from `fs04.hot` (flash) to `fs04.cold` (HDD), making MMseqs2/ColabFold `--db-load-mode 2` crawl (~23 MB/s). Check with `lfs getstripe`, recover with `lfs migrate -p hot` (e.g., `scripts/colabfoldsearch_migrateDB_hotpool.sbatch`) rather than re-downloading, never migrate tiny-file trees (`pdb/divided`), and always pass `-m 1024G` to `vmtouch` (default `-m 500M` silently skips larger files).
- **Tool-specific quirks:**
  - **Foldseek 10:** `createtsv` can emit NUL bytes (`\0`) inside numeric fields—pipe through `tr -d '\0'` before parsing.
  - **Spacedust:** Always pass `--threads 1` to `spacedust createsetdb` (buggy otherwise), and use short relative symlinks + `mmseqs createdb` above ~18k files to avoid `E2BIG`.
  - **MMseqs2:** Use a unique `tmp` dir per run/parameter combo (stale tmp collides), use `--cov-mode 2` for search vs. `0`/`1` for clustering, and match the `mmseqs` binary version that built the index.

## 6. Compute Hygiene & SLURM Operations

- **Never run heavy compute on login nodes** or directly on the `agy_rc`/`claude_rc` coordinator node (only 2 CPUs / 8 GB RAM). Always submit compute via `sbatch`.
- **Canonical submission & chaining:**
  ```bash
  J1=$(sbatch --parsable --chdir="$REPO_ROOT" scripts/<step1>.sbatch <args>)
  J2=$(sbatch --parsable --chdir="$REPO_ROOT" --dependency="afterok:${J1}" --kill-on-invalid-dep=yes scripts/<step2>.sbatch <args>)
  ```
  - Use `--dependency=afterok:<ids> --kill-on-invalid-dep=yes` for sequential steps so upstream failures cancel downstream jobs.
  - Use `--dependency=afterany:<ids>` for final scoring/summary/annotation steps when partial shard outputs should still be collected.
- **Monitoring & permission-friendly commands:** Use simple, prefix-matchable invocations aligned with `util/agy_hpc_settings.json` (avoid unnecessary wrapper binaries or `$(...)` when calling read/submit commands):
  - `squeue -u "$USER" -o "%.12i %.24j %.8T %.10M %.10l %.6D %R"`
  - `sacct -j <ids> --format=JobID,JobName%24,State,ExitCode,Elapsed,MaxRSS,NodeList -P`
  - `seff <jobid>` / `scontrol show job <jobid>` (interactive live view: `util/jwatch`)

## 7. Pipeline & Autonomy Contract

- Every multi-step run has a control file at `pipelines/<RUN_NAME>/PIPELINE.md` (template: `docs/PIPELINE_TEMPLATE.md`; full workflow: `.agents/skills/hpc-pipeline/SKILL.md`).
- **Always read the relevant `PIPELINE.md` before taking action**, and strictly follow its **Autonomy policy**:
  - **May do on your own** (unless overridden in `PIPELINE.md`): check job status, run done-checks, resubmit failed resumable tasks/parts up to 2× (raising `--mem`/`--time` up to partition max if OOM/TIMEOUT), edit scripts on a branch, queue the next step once the current done-check clearly passes, and update `PIPELINE.md`.
  - **Must ask James first:** run `rsync` (forbidden—suggest the command instead); delete, move, or overwrite existing outputs; exceed agreed GPU or MSA node concurrency; change scientific parameters (cutoffs, identity, coverage, seeds, template dates); drop persistently failing inputs; merge to `main` or modify scripts other active runs depend on; proceed when a done-check is ambiguous or projected outputs exceed the scratch quota ceiling.
- **Update `PIPELINE.md` on every check-in:** Keep **Status** current and prepend one concise, dated line (newest first) to **Log** with job IDs, counts, and who made any decision. Do not paste verbose transcripts.
- **Periodic monitoring:** Use `/schedule` (e.g., every 6 hours) while active; for 7-day `agy_rc` rollover continuity, see `.agy_rc/boot_prompt.txt` in `docs/agy_hpc_setup.md`.

## 8. Key Reference Files

- `util/config.sh`, `util/functions.sh`, `util/slurm_defaults.sh`, `util/touch_sbatch.sh`, `util/agy_hpc_settings.json`
- `docs/agy_hpc_setup.md`, `docs/colabfold_search_lustre_issues.md`, `docs/incident_2026-12-21_msa_loss.md`, `docs/alphafast_patch.md`, `docs/PIPELINE_TEMPLATE.md`
- `.agents/skills/hpc-pipeline/SKILL.md`
