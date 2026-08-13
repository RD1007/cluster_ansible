#!/usr/bin/env bash
# Container smoke test for the hardware-independent roles: common,
# security, users_ssh, apptainer, lmod, munge (the last three land in later
# phases — this script skips whichever don't exist yet rather than failing).
#
# Runs a real systemd inside the container (not just `sleep infinity`) since
# these roles manage systemd services (firewalld, auditd, sshd, chronyd) —
# `--privileged` is the simplest reliable way to get that across both Podman
# and Docker without hand-tuning cgroup mounts. This is a local dev
# convenience against a short-lived, auto-removed container; don't run it
# against an untrusted image or reuse the same relaxed flags for anything
# that isn't throwaway.
#
# Usage: scripts/container-smoke.sh
set -euo pipefail
cd "$(dirname "$0")/.."

if command -v podman >/dev/null 2>&1; then
  RUNTIME=podman
elif command -v docker >/dev/null 2>&1; then
  RUNTIME=docker
else
  echo "container-smoke: neither podman nor docker found" >&2
  exit 1
fi

IMAGE="rockylinux:9"
CONTAINER_NAME="scc26-smoke"
SMOKE_PORT="${SMOKE_PORT:-2298}"
WORKDIR="$(mktemp -d)"
SMOKE_KEY="$WORKDIR/id_ed25519"
ROLES=(common security users_ssh apptainer lmod munge)

cleanup() {
  "$RUNTIME" rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
  rm -rf "$WORKDIR"
}
trap cleanup EXIT

echo "container-smoke: runtime=$RUNTIME image=$IMAGE"
ssh-keygen -t ed25519 -f "$SMOKE_KEY" -N "" -q

"$RUNTIME" run -d --name "$CONTAINER_NAME" \
  --hostname smoke-n1 \
  --privileged \
  -p "${SMOKE_PORT}:22" \
  "$IMAGE" /usr/sbin/init >/dev/null

echo "container-smoke: installing python3 + sshd"
"$RUNTIME" exec "$CONTAINER_NAME" bash -c '
  set -e
  dnf install -y python3 openssh-server sudo >/dev/null
  ssh-keygen -A >/dev/null
  mkdir -p /root/.ssh && chmod 700 /root/.ssh
  systemctl enable --now sshd >/dev/null
'
"$RUNTIME" cp "${SMOKE_KEY}.pub" "$CONTAINER_NAME:/root/.ssh/authorized_keys"
"$RUNTIME" exec "$CONTAINER_NAME" bash -c 'chown root:root /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys'

SMOKE_INVENTORY="$WORKDIR/inventory.yml"
cat > "$SMOKE_INVENTORY" <<EOF
all:
  vars:
    ansible_host: 127.0.0.1
    ansible_port: $SMOKE_PORT
    ansible_user: root
    ansible_ssh_private_key_file: $SMOKE_KEY
    ansible_ssh_common_args: "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null"
  children:
    head:
      hosts: {smoke-n1: {}}
    compute:
      hosts: {smoke-n1: {}}
    gpu:
      hosts: {smoke-n1: {}}
EOF

SMOKE_PLAYBOOK="$WORKDIR/smoke.yml"
{
  echo "---"
  echo "- name: Container smoke test"
  echo "  hosts: all"
  echo "  become: true"
  echo "  vars:"
  echo "    cluster_name: smoke"
  echo "    fabric_mode: none"
  echo "    users_ssh_ldap_managed: true"
  echo "  roles:"
  for role in "${ROLES[@]}"; do
    if [[ -d "roles/$role" ]]; then
      echo "    - $role"
    else
      echo "container-smoke: skipping $role (not built yet)" >&2
    fi
  done
} > "$SMOKE_PLAYBOOK"

echo "container-smoke: waiting for sshd"
for _ in $(seq 1 30); do
  if ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=2 \
      -i "$SMOKE_KEY" -p "$SMOKE_PORT" root@127.0.0.1 true 2>/dev/null; then
    break
  fi
  sleep 1
done

ansible-playbook -i "$SMOKE_INVENTORY" "$SMOKE_PLAYBOOK"
