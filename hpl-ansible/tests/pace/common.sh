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
    "$VENV/bin/ansible-playbook" -i "${HPL_TEST_INVENTORY:-tests/pace/inventory.yml}" -e @"$vars" "$@"
}

# Multi-node tests: an inventory of every node in this job, all reached over SSH
# (this one too), so the launcher's srun runs outside the job's environment, as it
# does when Ansible runs from a head node. Prints the inventory path.
# $1, $2 (optional): hw_profile for the last node and for the others, to test nodes
# with different CPUs (the vars file then must not set hw_profile: extra vars win).
job_inventory() {
    local inv=$HPL_TEST_ROOT/inventory-$SLURM_JOB_ID.yml h last
    last=$(scontrol show hostnames "$SLURM_JOB_NODELIST" | tail -1)
    {
        echo "all:"
        echo "  children:"
        echo "    build: {hosts: {localhost: {ansible_connection: local}}}"
        echo "    hpl_nodes:"
        echo "      hosts:"
        for h in $(scontrol show hostnames "$SLURM_JOB_NODELIST"); do
            if [[ -n ${1:-} && $h == "$last" ]]; then echo "        $h: {hw_profile: $1}"
            elif [[ -n ${2:-} ]]; then echo "        $h: {hw_profile: $2}"
            else echo "        $h: {}"; fi
        done
    } > "$inv"
    echo "$inv"
}

# The cluster procedure's multi-node prerequisites, as far as PACE can check them
multi_prereqs() {
    srun --mpi=list
    local h
    for h in $(scontrol show hostnames "$SLURM_JOB_NODELIST"); do
        ssh -o BatchMode=yes "$h" 'echo "$(hostname -s): ssh ok; SLURM_JOB_ID over ssh: ${SLURM_JOB_ID:-unset}; cpus $(grep Cpus_allowed_list /proc/self/status | cut -f2); /tmp on $(df --output=source /tmp | tail -1)"'
    done
}

# Node-local work dirs vanish with the job; copy each node's to scratch (logs only, no images)
save_workdirs() {  # $1 = work dir on the nodes
    local dest=$HPL_TEST_ROOT/$SLURM_JOB_NAME-$SLURM_JOB_ID h
    mkdir -p "$dest"
    for h in $(scontrol show hostnames "$SLURM_JOB_NODELIST"); do
        mkdir -p "$dest/$h"
        ssh -o BatchMode=yes "$h" tar -C "$1" -cf - --exclude='*.sif' . | tar -C "$dest/$h" -xf - || true
    done
    echo "work dirs saved to $dest"
}
