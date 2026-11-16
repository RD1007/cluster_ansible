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

# resolve <expected> <variable> <inventory> <host> [extra -e args...]
resolve() {
  local expected=$1 var=$2 inv=$3 host=$4; shift 4
  local got
  got=$(ansible -i "inventories/$inv" "$host" -c local -m debug \
          -a "var=$var" "$@" 2>/dev/null \
        | sed -n 's/.*"'"$var"'": *//p' | tr -d ' "')
  if [[ "$got" == "$expected" ]]; then
    printf '  ok    %-22s %-46s %s W\n' "$var" "$*" "$got"
  else
    printf '  FAIL  %-22s %-46s expected %s W, got %s\n' "$var" "$*" "$expected" "${got:-<error>}"
    fail=1
  fi
}

# scc26 inputs (group_vars/all/power.yml, host_vars/scc26-n3.yml): 10 kW, 10%
# margin, 6% derate, CPUs 4 x 360 + 2 x 240 = 1920 W, platform 3 x 664 = 1992 W,
# switch 256 W (measured), 12 GPUs clamped to [300, 600]:
#   ((10000*0.90 - 256) * 0.94 - 1920 - 1992) / 12 = 358.9
echo "power-math: scc26 (12 GPUs, 10 kW budget)"
B=gpu_power_cap_budget
resolve 359 $B scc26 scc26-n1
resolve 300 $B scc26 scc26-n1 -e power_budget_watts=3000        # clamps to gpu_min_watts
resolve 600 $B scc26 scc26-n1 -e power_budget_watts=100000      # clamps to gpu_max_watts
resolve 437 $B scc26 scc26-n1 -e power_safety_margin=0          # (9744*0.94-3912)/12 = 437.3
resolve 403 $B scc26 scc26-n1 -e power_psu_derate=0             # (8744-3912)/12 = 402.7
resolve 179 $B scc26 scc26-n1 -e gpus_per_node=8 -e gpu_min_watts=100   # hardware Plan B: 4307.4/24 = 179.5
resolve 275 $B scc26 scc26-n1 -e power_platform_reserve_watts=3000 -e gpu_min_watts=100  # 3299.4/12
resolve 340 $B scc26 scc26-n1 -e power_switch_watts=500         # (8500*0.94-3912)/12 = 339.8
resolve 339 $B scc26 scc26-n1 -e power_cpu_total_watts=2160     # CPUs at TDP: 4 x 400 + 2 x 280
# what's applied: the budget cap, held at or below the team's thermal cap
resolve 600 gpu_power_cap scc26 scc26-n1                        # requested override; configuration only
resolve 600 gpu_power_cap scc26 scc26-n3
resolve 300 gpu_power_cap scc26 scc26-n1 -e gpu_power_cap_override_watts=   # min(359, 300)
resolve 359 gpu_power_cap scc26 scc26-n1 -e gpu_power_cap_override_watts= -e gpu_thermal_cap_watts=450

echo "power-math: pho (1 GPU node, clamped by gpu_max_watts)"
resolve 300 gpu_power_cap pho pho-gpu1.cc.gatech.edu

# The budget cap must keep the whole cluster under the penalty line it was derived
# from: GPUs + CPUs + platform (DC) back to the wall, plus the switch (AC).
echo "power-math: derived cluster total stays under the 10 kW penalty line"
total=$(ansible -i inventories/scc26 scc26-n1 -c local -m debug -a \
  "msg={{ (((gpu_power_cap_budget|int)*(gpus_per_node|int)*(groups['gpu']|length) + (power_cpu_total_watts|float) + (power_platform_reserve_watts|int)) / (1 - (power_psu_derate|float)) + (power_switch_watts|float)) | round | int }}" \
  2>/dev/null | sed -n 's/.*"msg": *//p' | tr -d ' "')
if [[ -n "$total" && "$total" -lt 10000 ]]; then
  printf '  ok    %-46s %s W < 10000 W\n' "cluster total at the wall" "$total"
else
  printf '  FAIL  %-46s %s W\n' "cluster total at the wall" "${total:-<error>}"
  fail=1
fi

[[ $fail -eq 0 ]] && echo "power-math: all cases pass" || echo "power-math: FAILURES above"
exit $fail
