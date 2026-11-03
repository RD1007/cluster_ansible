# Shared setup for the PACE test jobs; sourced by the *.sbatch scripts.

# Work, images and Apptainer's layer cache on scratch, not $HOME (quota)
export HPL_TEST_ROOT=${HPL_TEST_ROOT:-$HOME/scratch/hpl-test}
export APPTAINER_CACHEDIR=$HPL_TEST_ROOT/apptainer-cache
export APPTAINER_TMPDIR=${TMPDIR:-/tmp}   # build temp on node-local disk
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
    module load python/3.11.9
    python3 -m venv "$VENV"
    "$VENV/bin/pip" install -q ansible-core==2.19.14   # version these playbooks were tested with
fi

run_playbooks() {  # $1 = vars file, rest = playbooks
    local vars=$1
    shift
    "$VENV/bin/ansible-playbook" -i tests/pace/inventory.yml -e @"$vars" "$@"
}
