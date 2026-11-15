# Shared setup for the SCC26 cxl Slurm job; sourced by the *.sbatch scripts.

# Work, images and Apptainer's layer cache off $HOME if you have scratch; the final
# HPL matrix lives in RAM, so only the image (~0.4 GB) + logs land here.
export HPL_TEST_ROOT=${HPL_TEST_ROOT:-$HOME/hpl-test}
export APPTAINER_CACHEDIR=$HPL_TEST_ROOT/apptainer-cache
export APPTAINER_TMPDIR=${TMPDIR:-/tmp}   # build temp on node-local disk (cxl /tmp is large)
mkdir -p "$HPL_TEST_ROOT" "$APPTAINER_CACHEDIR"

echo "node $(hostname)  job ${SLURM_JOB_ID:-none}  cpus $(nproc)  root $HPL_TEST_ROOT"
command -v apptainer >/dev/null || module load apptainer 2>/dev/null || true
if ! command -v apptainer >/dev/null; then
    echo "apptainer not found on $(hostname)" >&2
    exit 1
fi
apptainer --version

VENV=$PWD/.venv
if [[ ! -x $VENV/bin/ansible-playbook ]]; then
    command -v python3 >/dev/null || module load python 2>/dev/null || true
    python3 -m venv "$VENV"
    "$VENV/bin/pip" install -q ansible-core==2.19.14   # version these playbooks were tested with
fi

run_playbooks() {  # $1 = vars file, rest = playbooks
    local vars=$1
    shift
    "$VENV/bin/ansible-playbook" -i tests/cxl/inventory.yml -e @"$vars" "$@"
}
