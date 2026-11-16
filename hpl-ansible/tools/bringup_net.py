#!/usr/bin/env python3
"""Cross-node checks for bringup.yml. Runs on the launcher, inside the Slurm
allocation, with the network preset's environment for --mode (plus hpl_run_env and
SLURM_JOB_ID) already set. Every MPI test is tools/mpi_ping.c inside the image,
started like HPL: srun --mpi=pmix -> bringup-rank.sh -> apptainer exec.

Prints one line per result, for bringup.yml to collect:
  CHECK|<name>|PASS/WARN/FAIL|<detail>
  LINK|<host a>|<nic a>|<host b>|<nic b>|OK/FAIL|<detail>   (cpu mode, --pins given)
  MAP|<set>|<host=nic,...>     one NIC per node that reaches every other node in the set,
                               only when MPI can't reach them all without pinning a NIC

The NIC tests check every NIC against every other node's NICs. Behind a switch
(the team's cluster) every combination should connect, so a failed one points at a
port, cable or switch problem. If MPI fails without pinning but works with one NIC
per node pinned, the MAP line gives that pinning (results/bringup/nic-map.yml).
On a switchless cluster, where each NIC is cabled to one other node, the same tests
find which NIC reaches which node: one NIC per node can link 2 nodes, but not a
triangle of 3."""
import argparse
import itertools
import os
import re
import shlex
import signal
import subprocess


def say(*fields):
    print("|".join(str(f).replace("|", "/").replace("\n", " ").strip() for f in fields), flush=True)


def run(cmd, env=None, timeout=90):
    """(rc, output). On timeout, stop srun the way Ctrl-C twice does, so Slurm ends
    the job step instead of leaving it running (and holding the nodes' CPUs)."""
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    except OSError as e:
        return 127, str(e)
    try:
        out, _ = p.communicate(timeout=timeout)
        return p.returncode, out.decode(errors="replace")
    except subprocess.TimeoutExpired:
        for sig, wait in ((signal.SIGINT, 2), (signal.SIGINT, 30), (signal.SIGKILL, 10)):
            p.send_signal(sig)
            try:
                out, _ = p.communicate(timeout=wait)
                break
            except subprocess.TimeoutExpired:
                out = b""
        return 124, "timed out after %d s: %s" % (timeout, out.decode(errors="replace")[-300:])


def last_error(out, n=2):
    lines = [l.strip() for l in out.splitlines()
             if re.search(r"rror|ERROR|cannot|unreachable|not found|fail|abort|timed out|CANCELLED",
                          l, re.I)]
    return " / ".join(lines[-n:])[:300] or out.strip().splitlines()[-1][:300] if out.strip() else "no output"


class Net:
    def __init__(self, args):
        self.a = args
        # srun --time per test: a test that can't connect may hang. Starting the
        # containers can take a while on a busy shared file system.
        # --overlap: by default a step asks for all of the job's memory, so one hung
        # test would block every later one
        self.srun = (["srun"] + shlex.split(args.srun_args)
                     + ["--time=%d" % args.step_minutes, "--overlap"])
        self.timeout = 60 * args.step_minutes + 90
        self.n = 0

    def step(self, hosts, cmd=None, nic_map=None, per_node=1, label="test"):
        env = dict(os.environ)
        if nic_map:
            env["HPL_NIC_MAP"] = ",".join("%s=%s" % kv for kv in sorted(nic_map.items()))
            env["HPL_NIC_VAR"] = self.a.pin_var
        # GPU image: start it like a GPU HPL rank (rank.sh: apptainer exec --nv, the
        # job's CUDA_VISIBLE_DEVICES forwarded)
        nv = ["--nv"] if self.a.mode == "gpu" else []
        argv = self.srun + ["--nodes=%d" % len(hosts), "--nodelist=" + ",".join(hosts),
                            "--ntasks-per-node=%d" % per_node, "--ntasks=%d" % (per_node * len(hosts)),
                            "bash", self.a.rank] + nv + [self.a.sif, self.a.bin] + (cmd or [])
        rc, out = run(argv, env, self.timeout)
        if self.a.log_dir:
            # every test's full output, for when the one-line summary isn't enough
            self.n += 1
            name = "%02d-%s-%s.log" % (self.n, self.a.mode, re.sub(r"[^A-Za-z0-9_.=-]+", "_", label))
            with open(os.path.join(self.a.log_dir, name), "w") as f:
                f.write("# %s\n# HPL_NIC_MAP=%s HPL_NIC_VAR=%s\n# rc=%d\n%s" % (
                    " ".join(shlex.quote(x) for x in argv), env.get("HPL_NIC_MAP", ""),
                    env.get("HPL_NIC_VAR", ""), rc, out))
        return rc, out

    def ping(self, hosts, nic_map=None):
        """(ok, detail): mpi_ping across hosts, one rank per node."""
        label = "ping-" + "+".join(("%s=%s" % (h, nic_map[h])) if nic_map else h for h in hosts)
        rc, out = self.step(hosts, nic_map=nic_map, label=label)
        pings = re.findall(r"^ping \S+ <-> (\S+): ([\d.]+) us, ([\d.]+) GB/s", out, re.M)
        if rc == 0 and "ping done" in out and len(pings) == len(hosts) - 1:
            return True, ", ".join("%s %s us %s GB/s" % p for p in pings)
        return False, "rc=%d: %s" % (rc, last_error(out))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["cpu", "gpu"], required=True)
    p.add_argument("--hosts", required=True, help="Slurm names of the nodes to test, comma list")
    p.add_argument("--all-hosts", default="", help="cpu mode: every node, for the allocation/SSH/link checks")
    p.add_argument("--sif", required=True)
    p.add_argument("--bin", required=True, help="mpi_ping binary built in that image")
    p.add_argument("--rank", required=True, help="tools/bringup-rank.sh on every node")
    p.add_argument("--srun-args", default="--mpi=pmix")
    p.add_argument("--pin-var", default="", help="variable that picks a rank's NIC (FI_OPX_HFI_SELECT, ...)")
    p.add_argument("--pins", default="", help="per host NIC values: 'host=v1/v2 host=v1/v2'")
    p.add_argument("--step-minutes", type=int, default=3, help="time limit of each MPI test")
    p.add_argument("--log-dir", default="", help="write each test's output here")
    a = p.parse_args()
    if a.log_dir:
        os.makedirs(a.log_dir, exist_ok=True)
    hosts = [h for h in a.hosts.split(",") if h]
    every = [h for h in (a.all_hosts or a.hosts).split(",") if h]
    net = Net(a)
    tag = a.mode

    if a.mode == "cpu":
        rc, out = run(["srun", "--mpi=list"], timeout=30)
        say("CHECK", "slurm: srun --mpi=list has pmix", "PASS" if "pmix" in out else "FAIL",
            " ".join(sorted(set(re.findall(r"pmix\w*", out)))) or out.strip()[:200])
        job = os.environ.get("SLURM_JOB_ID", "")
        if not job:
            say("CHECK", "slurm: inside an allocation", "FAIL",
                "SLURM_JOB_ID not set on the controller: run inside salloc/sbatch holding the nodes")
        else:
            rc, out = run(["bash", "-c", 'scontrol show hostnames "$(squeue -h -j %s -o %%N)"' % job], timeout=30)
            held = set(out.split())
            missing = [h for h in every if h not in held]
            say("CHECK", "slurm: allocation %s holds the nodes" % job, "FAIL" if missing else "PASS",
                ("missing " + ",".join(missing)) if missing else ",".join(every))
        bad = []
        for h in every:
            rc, out = run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", h, "true"], timeout=30)
            if rc:
                bad.append("%s (%s)" % (h, last_error(out, 1)))
        say("CHECK", "ssh: launcher reaches every node without a password", "FAIL" if bad else "PASS",
            ", ".join(bad) or ",".join(every))

    # PMIx variables reach the container on every node
    rc, out = net.step(hosts, ["bash", "-c", 'echo "PMIXRANK $(hostname -s) ${PMIX_RANK:-unset}"'],
                       label="pmix")
    seen = re.findall(r"^PMIXRANK (\S+) (\S+)", out, re.M)
    ranks = sorted(r for _, r in seen)
    ok = rc == 0 and ranks == [str(i) for i in range(len(hosts))] and len({h for h, _ in seen}) == len(hosts)
    say("CHECK", "%s: PMIx reaches the container on every node" % tag, "PASS" if ok else "FAIL",
        " ".join("%s=%s" % s for s in seen) if ok else "rc=%d: %s" % (rc, last_error(out)))
    if not ok:
        say("CHECK", "%s: MPI tests" % tag, "FAIL", "skipped: ranks don't start")
        return

    pins = {}
    for item in a.pins.split():
        h, _, vals = item.partition("=")
        pins[h] = [v for v in vals.split("/") if v]
    links = {}
    if a.mode == "cpu" and len(every) > 1:
        for x, y in itertools.combinations(every, 2):
            ok, detail = net.ping([x, y])
            say("CHECK", "cpu: MPI %s <-> %s, NIC not pinned" % (x, y), "PASS" if ok else "WARN", detail)
            choice = any(len(v) > 1 for v in pins.values())
            if a.pin_var and choice and pins.get(x) and pins.get(y):
                for px, py in itertools.product(pins[x], pins[y]):
                    ok, detail = net.ping([x, y], {x: px, y: py})
                    links[(x, px, y, py)] = ok
                    say("LINK", x, px, y, py, "OK" if ok else "FAIL", detail)

    if len(hosts) < 2:
        return
    unpinned_ok = {}
    for members in [hosts] + ([every] if a.mode == "cpu" and set(every) != set(hosts) else []):
        ok, detail = net.ping(members)
        unpinned_ok[tuple(members)] = ok
        name = "%s: MPI across %d nodes (%s), NIC not pinned" % (tag, len(members), ",".join(members))
        say("CHECK", name, "PASS" if ok else ("FAIL" if members == hosts else "WARN"), detail)
    if a.mode != "cpu" or not links:
        return

    def linked(x, px, y, py):
        return links.get((x, px, y, py)) or links.get((y, py, x, px))

    bad = ["%s:%s-%s:%s" % k for k, v in links.items() if not v]
    say("CHECK", "cpu: every NIC reaches every other node's NICs (%d combinations)" % len(links),
        "WARN" if bad else "PASS",
        ("failed: %s (behind a switch all should work: port, cable or switch?)" % ", ".join(bad))
        if bad else "all connected")

    for set_name, members in (("cpu", hosts), ("all", every)):
        if len(members) < 2 or (set_name == "all" and members == hosts):
            continue
        choices = [pins.get(h, []) for h in members]
        found = None
        for combo in itertools.product(*choices):
            pick = dict(zip(members, combo))
            if all(linked(x, pick[x], y, pick[y]) for x, y in itertools.combinations(members, 2)):
                found = pick
                break
        label = "%s nodes %s" % (set_name, ",".join(members))
        # a map is only needed if MPI can't reach every node without pinning a NIC;
        # pinning otherwise just puts every rank of a node on one NIC
        needed = not unpinned_ok.get(tuple(members), False)
        if found and not needed:
            say("CHECK", "NIC map for " + label, "PASS",
                "not needed: MPI reached every node without pinning a NIC")
            continue
        if not found:
            ok_links = ["%s:%s-%s:%s" % k for k, v in links.items() if v and k[0] in members and k[2] in members]
            say("CHECK", "NIC map for " + label, "FAIL" if needed else "WARN",
                "no single NIC per node reaches every other node (a bad port or cable, or "
                "no switch?)%s. Working links: %s" % (
                    "" if needed else ", but MPI reached every node without pinning",
                    ", ".join(ok_links) or "none"))
            continue
        ok, detail = net.ping(members, found)
        say("MAP", set_name, ",".join("%s=%s" % kv for kv in sorted(found.items())))
        say("CHECK", "MPI across %s, NIC pinned %s" % (label, found), "PASS" if ok else "FAIL", detail)


if __name__ == "__main__":
    main()
