#!/usr/bin/env bash
# Power-math regression test. The GPU cap is the one number in this repo a
# silent edit can turn into a competition penalty, so pin it against a table
# of inputs and expected outputs.
#
# Expectations are derived independently from the formula documented in
# docs/05-gpu-and-power.md, not copied from a previous run — the point is to
# catch the formula changing, so re-deriving from the doc is the whole test.
#
# Run directly, or via `make check`. Touches no node and no network.
set -uo pipefail
cd "$(dirname "$0")/.."

fail=0

# resolve <expected> <inventory> <host> [extra -e args...]
resolve() {
  local expected=$1 inv=$2 host=$3; shift 3
  local got
  got=$(ansible -i "inventories/$inv" "$host" -c local -m debug \
          -a "var=gpu_power_cap" "$@" 2>/dev/null \
        | sed -n 's/.*"gpu_power_cap": *//p' | tr -d ' "')
  if [[ "$got" == "$expected" ]]; then
    printf '  ok    %-46s %s W\n' "$*" "$got"
  else
    printf '  FAIL  %-46s expected %s W, got %s\n' "$*" "$expected" "${got:-<error>}"
    fail=1
  fi
}

echo "power-math: scc26 (12 GPUs, 10 kW budget)"
resolve 483 scc26 scc26-n1
resolve 200 scc26 scc26-n1 -e power_budget_watts=3000        # clamps to gpu_min_watts
resolve 600 scc26 scc26-n1 -e power_budget_watts=100000      # clamps to gpu_max_watts
resolve 562 scc26 scc26-n1 -e power_safety_margin=0
resolve 528 scc26 scc26-n1 -e power_psu_derate=0
resolve 242 scc26 scc26-n1 -e gpus_per_node=8                # hardware Plan B
resolve 350 scc26 scc26-n1 -e power_platform_reserve_watts=3000

echo "power-math: pho (1 GPU node, clamped by gpu_max_watts)"
resolve 300 pho pho-gpu1.cc.gatech.edu

# The cap must keep the whole cluster under the penalty line it was derived from.
echo "power-math: derived cluster total stays under the 10 kW penalty line"
total=$(ansible -i inventories/scc26 scc26-n1 -c local -m debug -a \
  "msg={{ (gpu_power_cap|int)*gpus_per_node*(groups['gpu']|length) + cpu_tdp_watts*cpus_per_node*(groups['compute']|length) + (power_platform_reserve_watts|int) }}" \
  2>/dev/null | sed -n 's/.*"msg": *//p' | tr -d ' "')
if [[ -n "$total" && "$total" -lt 10000 ]]; then
  printf '  ok    %-46s %s W < 10000 W\n' "cluster total" "$total"
else
  printf '  FAIL  %-46s %s W\n' "cluster total" "${total:-<error>}"
  fail=1
fi

[[ $fail -eq 0 ]] && echo "power-math: all cases pass" || echo "power-math: FAILURES above"
exit $fail
