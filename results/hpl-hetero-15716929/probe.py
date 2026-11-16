import glob, json, os, re, subprocess, sys
xhpl, out = sys.argv[1], sys.argv[2]
def read(p, d=""):
    try:
        return open(p).read().strip()
    except OSError:
        return d
def cpulist(s):
    r = []
    for part in filter(None, s.split(",")):
        a, _, b = part.partition("-")
        r.extend(range(int(a), int(b or a) + 1))
    return r
allowed = sorted(os.sched_getaffinity(0))
cores = {}                                      # (socket, core) -> first hw thread
for c in allowed:
    t = "/sys/devices/system/cpu/cpu%d/topology/" % c
    cores.setdefault((int(read(t + "physical_package_id", "0")), int(read(t + "core_id", str(c)))), c)
sockets = sorted({s for s, _ in cores})
per_socket = min(sum(1 for s, _ in cores if s == k) for k in sockets)
l3 = cpulist(read("/sys/devices/system/cpu/cpu%d/cache/index3/shared_cpu_list" % allowed[0]))
l3_cores = len({k for k, c in cores.items() if c in l3}) or per_socket
ddr_kib = 0
for n in glob.glob("/sys/devices/system/node/node[0-9]*"):
    if read(n + "/cpulist"):                    # CXL nodes have no CPUs
        m = re.search(r"MemTotal:\s+(\d+) kB", read(n + "/meminfo"))
        ddr_kib += int(m.group(1)) if m else 0
# a job that doesn't hold the whole node may have a memory limit (cgroup v2)
cg = read("/proc/self/cgroup").rpartition("::")[2]
while cg:
    lim = read("/sys/fs/cgroup%s/memory.max" % cg)
    if lim.isdigit():
        ddr_kib = min(ddr_kib, int(lim) // 1024)
    cg = cg.rpartition("/")[0]
info = open("/proc/cpuinfo").read()
model = re.search(r"model name\s*:\s*(.*)", info).group(1).strip()
flags = re.search(r"flags\s*:\s*(.*)", info).group(1).split()
# base clock: known parts, then sysfs, then the model name, then lscpu's max
known = {"EPYC 9655": 2.6, "EPYC 9355": 3.55}
ghz = next((g for k, g in known.items() if k in model), None)
if ghz is None and read("/sys/devices/system/cpu/cpu0/cpufreq/base_frequency"):
    ghz = int(read("/sys/devices/system/cpu/cpu0/cpufreq/base_frequency")) / 1e6
if ghz is None:
    m = re.search(r"@\s*([\d.]+)\s*GHz", model)
    ghz = float(m.group(1)) if m else None
if ghz is None:
    m = re.search(r"CPU max MHz:\s*([\d.]+)", subprocess.run(["lscpu"], capture_output=True, text=True).stdout)
    ghz = float(m.group(1)) / 1000 if m else 2.0
fpc = 32 if "avx512f" in flags else 16 if "fma" in flags else 8
ldd = subprocess.run(["ldd", xhpl], capture_output=True, text=True)
host = os.environ.get("SLURMD_NODENAME") or os.uname().nodename.split(".")[0]
print(json.dumps({
    "host": host, "model": model, "sockets": len(sockets), "cores_per_socket": per_socket,
    "l3_cores": l3_cores, "ddr_gib": round(ddr_kib / 2**20, 1), "base_ghz": ghz,
    "peak_gflops": round(len(sockets) * per_socket * ghz * fpc, 1),
    "xhpl_missing": "" if ldd.returncode == 0 and "not found" not in ldd.stdout
                    else (ldd.stdout + ldd.stderr).strip()[-300:],
    "out_visible": os.path.isdir(out),
    "numactl": subprocess.run(["sh", "-c", "command -v numactl"], capture_output=True).returncode == 0,
}))
