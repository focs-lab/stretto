#!/usr/bin/env python3
"""Multi-node runs inside one Slurm allocation (experiments/cluster/README.md, docs/cluster.md).

The job script (slurm.sbatch) runs this script on the allocation's first node; every step
starts its ranks through Slurm, never over ssh (the compute nodes take none). The launcher is a
parameter of the job:

  srun     experiments/cluster/srun-mpirun: srun --mpi=pmix|pmi2 for every rank, inside the image
           when the runtime is apptainer (apptainer exec ... on every node); the harness itself
           (this script, the analysis, stretto.confirm) runs outside the image, on Python 3.10+
  mpirun   the MPI's own mpirun inside the allocation, which starts its daemons with srun: a
           native build only (modules.sh), since an mpirun inside the image has no srun

Programs built with either MPI library run under either launcher (the image's MPICH is built for
PMIx: srun --mpi=pmix, or Open MPI's mpirun as on one node). The steps share one output directory
OUT on the shared file system:

  setup    the job's record (OUT/job.json: machine, scheduler, job id, nodes, ranks per node,
           launcher, runtime, versions, commit, image and its sha256) and the environment every
           later step runs under (OUT/mpi.env); a probe checks that every node answers and sees OUT
  bimpl    the eager limit between two ranks on different nodes, and on one node, by
           experiments/b_impl.py (OUT/b_impl-<mpi>-{nodes,node}.csv)
  run      N runs of a program with a tool: plain, traced or delays (the replay library's
           random delays of the campaign, D50). A traced run writes its per-rank traces to the
           nodes' local disks (LOCAL), and they are collected into OUT/<name>/traced/runNN/trace
  analyse  the analysis of every collected trace (OUT/<name>/analyses.csv): its findings, the
           nodes the ranks ran on, and which alternatives take a message from another node
  replay   every finding of every trace forced by stretto.confirm on the same nodes, with its
           control (OUT/<name>/replays.csv)
  protocol-calibrate  the campaign's timeout calibration (RULE.md Section 2.1) of a configuration
           on the job's nodes: 10 runs of the fixed version per tool setting, then
           experiments/protocol/calibrate.py derive (OUT/protocol/results/<subject>/timeouts.csv)
  protocol one run of the campaign's own harness (experiments/protocol/run.py run: its file
           unchanged, its launcher constant set to the job's launcher, its ranks in blocks over
           every node) on the job's nodes, at the calibrated T, the row in
           OUT/protocol/results/<subject>/<tool>[-<setting>].csv
  protocol-replays  the campaign's replays (experiments/protocol/replays.py, unchanged) of the
           alternatives those traced runs predicted, on the job's nodes
  protocol-prereq  the uncounted runs a configuration's NINJA and MUST cells start from, as the
           campaign's schedule.py runs them before the calibration: NINJA's learning run of each
           version (the application-centric mode's files) and MUST's warm-up (its layout), at the
           calibration's cap; the rows in OUT/protocol/results/<subject>/{ninja-learn,must-warmup}.csv
  protocol-analyses  the analyses of a configuration's traced runs left for later (run.py
           --defer-analysis, job.sh DEFER=1), in parallel over every node of the job, each within
           the campaign's budget; then their complete rows go to the traced runs' table

With STRETTO_SCALED the protocol's steps know the configurations of experiments/cluster/scaled.py
(the campaign's subjects at more ranks, series S4). A traced run of the run step can be measured
instead of kept (--keep-traces -1: its trace's bytes and records on the nodes, then removed) and
timed by the program's own report (--timed: the seconds of its timed sections), as the tracer's
cost series (experiments/cluster/overhead.sh) take them.

NINJA's library and MUST, built natively by job.sh's buildtools step (experiments/ninja/build.sh,
experiments/cluster/must.sh), are where run.py looks: third_party/ninja/<mpi>/ in the tree, and
MUST under STRETTO_MUST_ROOT (run.MUST_ROOT, the image's /opt/must when unset). A MUST run's
ranks and MUST's tool processes are placed together in blocks over the nodes (protocol_map at the
process count of experiments/protocol/plan.py's must_procs), so the job asks for their slots.

Rows carry the campaign's common columns (experiments/protocol/rows.py: host, cpus, jobs,
timeout, seed, commit, superseded, outcome) and the job's: nodes, ppn, map, scheduler, job.

Where the files go: the harness's own temporary files (pin files, replay traces, run.py's run and
trace directories, b_impl.py's program) must be visible on every node, so the steps run with
TMPDIR=OUT/tmp; Open MPI's session directory, which holds sockets, stays node-local
(orte_tmpdir_base=/tmp).

usage: job.py setup --out OUT [--launcher srun|mpirun] [--pmi pmix|pmi2] [--runtime apptainer|native]
                    [--sif SIF] [--binds DIRS] [--mpirun PATH] [--local DIR] [--net IFACE|SUBNET]
                    [--hosts FILE] [--ppn N]       (--hosts outside Slurm only)
       job.py bimpl --out OUT [--mpi M]
       job.py run --out OUT --name NAME --tool plain|traced|delays --np N [--mpi M] [--runs R]
                  [--timeout T] [--ok REGEX] [--map node|slot|block] [--bind core|hwthread|none]
                  [--cwd DIR] [--env NAME=VALUE ...] [--keep-traces K] [--first I] [--timed REGEX] -- EXE [ARGS...]
       job.py env --out OUT [--map node|slot|block] [--np N] [--bind core|hwthread|none]
       job.py analyse --out OUT --name NAME [--sp]
       job.py replay --out OUT --name NAME [--timeout T] [--all] [--max K] -- EXE [ARGS...]
       job.py protocol-calibrate --out OUT --subject S --config C [--tools TOOL:SETTING ...] [--runs 10] [--cap SECONDS]
       job.py protocol --out OUT -- <run.py run arguments without --row; --timeout only to override the calibration>
       job.py protocol-replays --out OUT --subject S --config C [--timeout T] [--max K]
       job.py protocol-prereq --out OUT --subject S --config C [--tools TOOL:SETTING ...]
       job.py protocol-analyses --out OUT --subject S --config C [--weight W] [--per-node K]
"""
import argparse
import csv
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PROTOCOL = os.path.join(ROOT, "experiments", "protocol")
sys.path.insert(0, os.path.join(ROOT, "analysis"))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
sys.path.insert(0, PROTOCOL)
sys.path.insert(0, HERE)
import rows  # noqa: E402  (the campaign's common columns, read only)

if os.environ.get("STRETTO_SCALED"):
    # the campaign's subjects at more ranks (experiments/cluster/scaled.py, series S4)
    import scaled  # noqa: E402
    scaled.install()

SRUN_MPIRUN = os.path.join(HERE, "srun-mpirun")
TRACER = os.path.join(ROOT, "tracer", "bin", "{mpi}", "libstretto-trace.so")
PINLIB = os.path.join(ROOT, "replay", "bin", "{mpi}", "libstretto-pin.so")
# ranks_per_cpu: the ranks a node runs over the CPUs (hardware threads) the job has there, rounded
# up: 2 where a job places two ranks on each CPU to stay within its CPUs (5 Dec 2026)
JOB_FIELDS = ["nodes", "ppn", "map", "scheduler", "job", "ranks_per_cpu"]


# ------------------------------------------------------------------ the job

def scheduler():
    """(scheduler, job id) from the environment Slurm gives the job."""
    if os.environ.get("SLURM_JOB_ID"):
        return "slurm", os.environ["SLURM_JOB_ID"]
    return os.environ.get("STRETTO_SCHEDULER", "none"), os.environ.get("STRETTO_JOB_ID", str(os.getpid()))


def read_hosts(path):
    """The distinct hosts of a host list, in order: one per line (scontrol show hostnames),
    repeated once per slot (a PBS nodefile), or "host slots=N" (an Open MPI hostfile)."""
    out = []
    with open(path) as fh:
        for line in fh:
            h = line.split("#")[0].split()
            if h and h[0] not in out:
                out.append(h[0])
    return out


def tasks_per_node(text):
    """The ranks per node of Slurm's SLURM_NTASKS_PER_NODE or SLURM_TASKS_PER_NODE ("8(x2)", "8,4"):
    the first node's."""
    m = re.match(r"\d+", text or "")
    return int(m.group(0)) if m else 1


def slurm_nodes():
    """The allocation's nodes and ranks per node, from Slurm's environment."""
    p = subprocess.run(["scontrol", "show", "hostnames", os.environ["SLURM_JOB_NODELIST"]], stdout=subprocess.PIPE,
                       universal_newlines=True, check=True)
    return p.stdout.split(), tasks_per_node(os.environ.get("SLURM_NTASKS_PER_NODE") or os.environ.get("SLURM_TASKS_PER_NODE"))


def load(out):
    with open(os.path.join(out, "job.json")) as fh:
        return json.load(fh)


def placement(job, mapping, np=0):
    """Open MPI's mapping policy: by node (rank r on node r mod n), by slot (PPN ranks on a node
    before the next), or in blocks (np / n consecutive ranks on each node, ppr:K:node, so that a
    program of fewer ranks than the allocation's slots still spans every node)."""
    if mapping == "block":
        n = len(job["nodes"])
        return "ppr:%d:node" % max(1, -(-np // n)) if np else "slot"
    return "node" if mapping == "node" else "slot"


def mpi_env(job, mapping="node", np=0, bind="core"):
    """The environment of every launch of the job: the launcher (STRETTO_MPIRUN, which
    stretto.confirm and b_impl.py take too), the placement (placement()), the binding (one core
    per rank by default; hwthread when a node runs more ranks than it has cores, none), the
    image's prefix and compilers, the network interface; MPI's session directory node-local, the
    harness's temporary files on the shared file system."""
    env = {"STRETTO_MPIRUN": job["mpirun"], "STRETTO_PPN": str(job["ppn"]),
           "OMPI_MCA_rmaps_base_mapping_policy": placement(job, mapping, np),
           "OMPI_MCA_hwloc_base_binding_policy": bind,
           "OMPI_MCA_orte_tmpdir_base": "/tmp",
           "TMPDIR": job["tmp"]}
    if bind in ("hwthread", "overload"):
        env["OMPI_MCA_hwloc_base_use_hwthreads_as_cpus"] = "1"
    if bind == "overload":
        # more ranks on a node than its CPUs: each hardware thread takes two (or more) ranks in turn
        env.update({"OMPI_MCA_hwloc_base_binding_policy": "hwthread:overload-allowed",
                    "OMPI_MCA_rmaps_base_oversubscribe": "1"})
    if job.get("hostfile"):
        env["OMPI_MCA_orte_default_hostfile"] = job["hostfile"]
    if job["launcher"] == "srun":
        env.update({"STRETTO_SRUN_MPI": job["pmi"], "STRETTO_NODE_EXEC": job.get("node_exec", "")})
    if job.get("node_exec"):
        # b_impl.py compiles its program with the image's wrappers
        env.update({"STRETTO_MPICC_OPENMPI": job["node_exec"] + " /usr/bin/mpicc.openmpi",
                    "STRETTO_MPICC_MPICH": job["node_exec"] + " /usr/bin/mpicc.mpich"})
    elif job.get("mpich_prefix"):
        # natively: the system's Open MPI, the image's MPICH unpacked by mpich.sh
        env.update({"STRETTO_MPICC_OPENMPI": "/usr/bin/mpicc.openmpi",
                    "STRETTO_MPICC_MPICH": os.path.join(job["mpich_prefix"], "bin", "mpicc.mpich")})
    if job.get("net"):
        # MPI's TCP transport (and Open MPI's own traffic) on that interface, MPICH's UCX too
        # (Open MPI takes an interface or a subnet, UCX only an interface: the subnet's on this node,
        # the same name on every node of one family)
        env.update({"OMPI_MCA_btl_tcp_if_include": job["net"], "OMPI_MCA_oob_tcp_if_include": job["net"],
                    "UCX_NET_DEVICES": job.get("net_iface") or job["net"], "STRETTO_TCP_IF": job["net"]})
    return env


def apply_env(job, mapping="node", np=0, bind="core"):
    os.environ.update(mpi_env(job, mapping, np, bind))
    os.makedirs(job["tmp"], exist_ok=True)


def iface_of(net):
    """The interface of this node on the subnet net ("192.168.48.0/21"); net itself if it names an
    interface."""
    if "/" not in net:
        return net
    import ipaddress
    want = ipaddress.ip_network(net, strict=False)
    out = subprocess.run(["ip", "-o", "-4", "addr", "show"], stdout=subprocess.PIPE, universal_newlines=True).stdout
    for line in out.splitlines():
        f = line.split()
        if len(f) > 3 and ipaddress.ip_interface(f[3]).ip in want:
            return f[1]
    raise SystemExit("job.py: no interface of this node is on %s" % net)


def version_of(cmd):
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=120)
        return p.stdout.strip().splitlines()[0] if p.stdout.strip() else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def setup(a):
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    sched, jid = scheduler()
    hostfile = ""
    if sched == "slurm":
        hosts, ppn = slurm_nodes()
        ppn = a.ppn or ppn
    else:
        if not (a.hosts and a.ppn):
            raise SystemExit("job.py: outside a Slurm allocation, give --hosts and --ppn")
        hosts, ppn = read_hosts(a.hosts), a.ppn
        hostfile = os.path.join(out, "hostfile")
        with open(hostfile, "w") as fh:
            fh.writelines("%s slots=%d\n" % (h, ppn) for h in hosts)
    if a.runtime == "apptainer" and a.launcher == "mpirun":
        raise SystemExit("job.py: an mpirun inside the image cannot start daemons on the other nodes (no srun "
                         "inside, no ssh between nodes): use --launcher srun with --runtime apptainer")
    node_exec = ""
    if a.runtime == "apptainer":
        if not a.sif:
            raise SystemExit("job.py: --runtime apptainer needs --sif")
        node_exec = "apptainer exec" + (" --bind " + a.binds if a.binds else "") + " " + os.path.abspath(a.sif)
    mpirun = SRUN_MPIRUN if a.launcher == "srun" else (a.mpirun or shutil.which("mpirun") or "/usr/bin/mpirun.openmpi")
    inside = node_exec.split()
    mpich_prefix = ""
    if a.runtime == "native":
        mpich_prefix = os.path.abspath(a.mpich_prefix or os.environ.get("MPICH_PREFIX")
                                       or os.path.expanduser("~/opt/mpich-4.2.0-ubuntu"))
    mpichversion = os.path.join(mpich_prefix, "bin", "mpichversion") if mpich_prefix else "mpichversion"
    from provenance import code_commit
    # the commit the submission pinned the job's code at (submit-protocol.sh runs the chain from a
    # worktree at it): the code that runs must be that commit
    pinned = os.environ.get("STRETTO_PINNED", "")
    if pinned:
        head = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], stdout=subprocess.PIPE,
                              universal_newlines=True).stdout.strip()
        if head != pinned:
            raise SystemExit("job.py: the job was submitted at %s, but %s is at %s" % (pinned, ROOT, head or "no commit"))
    job = {"machine": rows.host(), "scheduler": sched, "job": jid, "nodes": hosts, "ppn": ppn, "hostfile": hostfile,
           "tmp": os.path.join(out, "tmp"), "local": a.local or os.environ.get("STRETTO_LOCAL") or "/tmp",
           "launcher": a.launcher, "pmi": a.pmi, "runtime": a.runtime, "mpirun": mpirun, "node_exec": node_exec,
           "mpich_prefix": mpich_prefix, "net": a.net, "net_iface": iface_of(a.net) if a.net else "",
           "versions": {"openmpi": version_of(inside + ["/usr/bin/mpirun.openmpi", "--version"]) if inside or a.launcher == "srun"
                        else version_of([mpirun, "--version"]),
                        "mpich": version_of(inside + [mpichversion]),
                        "srun": version_of(["srun", "--version"]) if sched == "slurm" else "",
                        "python": sys.version.split()[0]},
           "commit": os.environ.get("STRETTO_COMMIT") or code_commit(), "pinned": pinned, "checkout": ROOT,
           "image": {"path": os.path.abspath(a.sif), "sha256": sha256(a.sif)} if a.sif else {},
           "created": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    apply_env(job)
    # every node answers, and the job's processes see the same file system there
    probe = subprocess.run(["/usr/bin/timeout", "300", mpirun, "-np", str(len(hosts)), "--map-by", "node", "sh", "-c",
                            'echo "$(hostname) $(test -d %s && echo shared || echo not-shared)"' % shlex.quote(out)],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, stdin=subprocess.DEVNULL)
    seen = sorted(probe.stdout.split("\n")[:-1])
    job["probe"] = seen
    with open(os.path.join(out, "job.json"), "w") as fh:
        json.dump(job, fh, indent=1)
    with open(os.path.join(out, "mpi.env"), "w") as fh:
        fh.writelines("export %s=%s\n" % (k, shlex.quote(v)) for k, v in sorted(mpi_env(job).items()))
    print("\n".join(seen) or probe.stderr[-2000:])
    if probe.returncode != 0 or len(seen) != len(hosts) or any(not s.endswith(" shared") for s in seen):
        raise SystemExit("job.py: the probe did not reach every node with the shared directory %s: %s"
                         % (out, probe.stderr[-1000:]))
    return 0


# ------------------------------------------------------------------ rows

def job_columns(job, mapping, np=0):
    """The job's columns; in blocks, ppn is the ranks placed on a node (np / nodes), not the
    allocation's tasks per node."""
    ppn = -(-np // len(job["nodes"])) if mapping == "block" and np else job["ppn"]
    per_node = -(-np // len(job["nodes"])) if np else 0
    return {"nodes": len(job["nodes"]), "ppn": ppn, "map": mapping, "scheduler": job["scheduler"], "job": job["job"],
            "ranks_per_cpu": max(1, -(-per_node // job["ppn"])) if per_node else ""}


def append(path, row):
    """Append a row to a CSV table, its header from the first row."""
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row), lineterminator="\n")
        if new:
            w.writeheader()
        w.writerow(row)


def common(job, timeout, seed="", outcome=""):
    return rows.common(timeout, seed=seed, jobs=1, cpus="", commit=job["commit"], category=outcome)


# ------------------------------------------------------------------ steps

# the settings of experiments/b_impl.py that two ranks on two nodes can run: not the forced
# shared-memory one; the TCP one only on a named interface (setup --net)
ACROSS = {"openmpi": ["openmpi-default", "openmpi-tcp-64"], "mpich": ["mpich-default", "mpich-nolocal-ucx-tcp"]}


def bimpl(a):
    """b_impl.py twice: two ranks on two nodes (by node), and two ranks on one node (by slot)."""
    job = load(a.out)
    rc = 0
    for mapping, where in (("node", "nodes"), ("slot", "node")):
        apply_env(job, mapping)
        out = os.path.join(os.path.abspath(a.out), "b_impl-%s-%s.csv" % (a.mpi, where))
        settings = []
        if where == "nodes":
            settings = ["--settings"] + [x for x in ACROSS[a.mpi] if job.get("net") or "tcp-64" not in x]
        p = subprocess.run([sys.executable, os.path.join(ROOT, "experiments", "b_impl.py"), "--mpi", a.mpi,
                            "--timeout", str(a.timeout), "--out", out] + settings)
        rc = rc or p.returncode
    return rc


def collect(job, src, dest, tries=3):
    """Every node's part of a node-local directory, copied into dest on the shared file system
    and removed from the node: one process per node. The launch across the nodes can fail as a
    run's can (an ORTE daemon that never called back, at 256 ranks): tried again, and False
    when every try failed."""
    os.makedirs(dest, exist_ok=True)
    script = 'if [ -d "$0" ]; then cp -a "$0"/. "$1"/ && rm -rf "$0"; fi'
    for _ in range(tries):
        p = subprocess.run(["/usr/bin/timeout", "600", job["mpirun"], "-np", str(len(job["nodes"])), "--map-by", "node",
                            "sh", "-c", script, src, dest], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           universal_newlines=True, stdin=subprocess.DEVNULL)
        if p.returncode == 0:
            return True
        print("job.py: collecting %s failed: %s" % (src, p.stderr[-1000:]), file=sys.stderr, flush=True)
    return False


def local_size(job, src):
    """(bytes, records) of a node-local trace directory summed over every node, measured where the
    trace was written, before it is collected or removed: the files' bytes (du -sb) and their
    lines, one record each; ("", "") when the measure failed."""
    script = 'if [ -d "$0" ]; then echo "$(du -sb "$0" | cut -f1) $(cat "$0"/rank-*.jsonl 2> /dev/null | wc -l)"; else echo "0 0"; fi'
    p = subprocess.run(["/usr/bin/timeout", "600", job["mpirun"], "-np", str(len(job["nodes"])), "--map-by", "node",
                        "--bind-to", "none", "sh", "-c", script, src], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True, stdin=subprocess.DEVNULL)
    got = [line.split() for line in p.stdout.splitlines() if len(line.split()) == 2]
    if p.returncode or len(got) != len(job["nodes"]):
        return "", ""
    return sum(int(b) for b, _ in got), sum(int(r) for _, r in got)


def timed(regex, text):
    """The sum of the seconds a program reports for its timed sections (the first group of every
    match of regex in its output), and how many it reported: ("", 0) when none."""
    xs = [float(m.group(1).replace("D", "E")) for m in re.finditer(regex, text)] if regex else []
    return (round(sum(xs), 6) if xs else ""), len(xs)


def discard(job, src):
    """Remove a node-local directory on every node (a traced run kept for its time only)."""
    subprocess.run(["/usr/bin/timeout", "600", job["mpirun"], "-np", str(len(job["nodes"])), "--map-by", "node",
                    "rm", "-rf", src], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)


def env(a):
    """The job's launch environment as shell assignments, for a harness run outside job.py on the
    job's nodes (experiments/replay_sample.py in experiments/cluster/scale.sh)."""
    job = load(a.out)
    os.makedirs(job["tmp"], exist_ok=True)
    for k, v in sorted(mpi_env(job, a.map, a.np, a.bind).items()):
        print("export %s=%s" % (k, shlex.quote(v)))
    return 0


def delays(np, i):
    """The campaign's random delays of run i (experiments/protocol/run.py, D50)."""
    import run as protocol_run
    return protocol_run.delays(np, i)


def run(a):
    from stretto.confirm import classify_rc
    job = load(a.out)
    apply_env(job, a.map, a.np, a.bind)
    exe, args = a.cmd[0], a.cmd[1:]
    base = os.path.join(os.path.abspath(a.out), a.name)
    lib = (TRACER if a.tool == "traced" else PINLIB).format(mpi=a.mpi)
    if a.tool in ("traced", "delays") and not os.path.isfile(lib):
        raise SystemExit("job.py: %s is missing (make -C tracer, make -C replay, MPI=%s)" % (lib, a.mpi))
    kept = 0
    first, timed_re = getattr(a, "first", 1), getattr(a, "timed", "")
    for i in range(first, first + a.runs):
        rd = os.path.join(base, a.tool, "run%02d" % i)
        if os.path.exists(rd):
            shutil.rmtree(rd)
        os.makedirs(rd)
        xs, seed = [x for kv in a.env for x in ("-x", kv)], ""
        if a.tool == "traced":
            local = os.path.join(job["local"], "stretto-%s" % re.sub(r"[^A-Za-z0-9._-]", "_", job["job"]), a.name, "run%02d" % i)
            xs += ["-x", "LD_PRELOAD=" + lib, "-x", "STRETTO_TRACE_DIR=" + local]
        elif a.tool == "delays":
            xs += ["-x", "LD_PRELOAD=" + lib]
            for k, v in delays(a.np, i).items():
                xs += ["-x", "%s=%s" % (k, v)]
            seed = str(i * 100 + a.np)
        cmd = ["/usr/bin/timeout", "-k", "5", str(a.timeout), job["mpirun"], "-np", str(a.np)] + xs + [exe] + args
        t0 = time.monotonic()
        p = subprocess.run(cmd, cwd=a.cwd or rd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           universal_newlines=True, errors="replace", stdin=subprocess.DEVNULL)
        el = time.monotonic() - t0
        for k, v in (("stdout", p.stdout), ("stderr", p.stderr)):
            with open(os.path.join(rd, k), "w") as fh:
                fh.write(v)
        result = classify_rc(p.returncode, p.stderr, el, a.timeout)
        ok = result == "FINISHED" and (not a.ok or bool(re.search(a.ok, p.stdout + p.stderr)))
        ranks, size, records = "", "", ""
        if a.tool == "traced" and (timed_re or a.keep_traces < 0):
            size, records = local_size(job, local)
        if a.tool == "traced" and a.keep_traces >= 0 and (not a.keep_traces or kept < a.keep_traces):
            copied = collect(job, local, os.path.join(rd, "trace"))
            ranks = len([f for f in os.listdir(os.path.join(rd, "trace")) if f.startswith("rank-")])
            if not copied:
                discard(job, local)
            if a.keep_traces and (ranks < a.np or not copied):
                # a run whose ranks did not all trace (one that failed while MPI started, as
                # connections between nodes timed out at 256 ranks) is not one of the K kept
                shutil.rmtree(os.path.join(rd, "trace"))
            else:
                kept += 1
        elif a.tool == "traced":
            discard(job, local)
        sec, nsec = timed(timed_re, p.stdout)
        row = {"name": a.name, "exe": exe, "args": " ".join(args), "tool": a.tool, "run": i, "np": a.np, "mpi": a.mpi,
               "result": result, "seconds": round(el, 1), "ok": ok, "trace_ranks": ranks, "bind": a.bind}
        if timed_re:
            # the program's own timed sections (NPB's "Time in seconds", hypre's wall clock times)
            row.update({"wall_s": round(el, 3), "timed_s": sec, "timed_sections": nsec})
        if timed_re or a.keep_traces < 0:
            row.update({"trace_bytes": size, "trace_records": records})
        row.update(job_columns(job, a.map, a.np))
        row.update(common(job, a.timeout, seed, rows.outcome(not ok, not ok)))
        append(os.path.join(base, "runs.csv"), row)
        what = ""
        if a.tool == "traced":
            what = (" trace %s bytes, %s records (removed)" % (size, records) if a.keep_traces < 0
                    else " ranks traced %s/%d" % (ranks, a.np))
        print("%s %s run %d: %s %.1f s ok=%s%s%s" % (a.name, a.tool, i, result, el, ok, what,
                                                    " timed %s s" % sec if timed_re else ""), flush=True)
    return 0


def traces(a):
    d = os.path.join(os.path.abspath(a.out), a.name, "traced")
    return [(r, os.path.join(d, r, "trace")) for r in sorted(os.listdir(d)) if os.path.isdir(os.path.join(d, r, "trace"))]


def cross_node(t, f):
    """Whether the finding's alternative takes a message from a rank on another node than the
    receiver's: None when the trace does not name the nodes or the finding has no pair."""
    if not t.node or f.recv is None or f.send is None:
        return None
    return t.node.get(f.recv[0]) != t.node.get(f.send[0])


def analyse(a):
    from stretto import trace
    from stretto.report import analyze
    job = load(a.out)
    for run_name, tdir in traces(a):
        t = trace.load(tdir)
        t0 = time.monotonic()
        rep = analyze(t, with_sp=a.sp)
        el = time.monotonic() - t0
        with open(os.path.join(os.path.dirname(tdir), "report.txt"), "w") as fh:
            fh.write("\n".join(str(f) for f in rep.findings) + "\nstatus: %s\n" % rep.status())
        counts, cross = {}, 0
        for f in rep.findings:
            k = "%s/%s" % (f.cls, f.level)
            counts[k] = counts.get(k, 0) + 1
            cross += bool(cross_node(t, f))
        row = {"name": a.name, "run": run_name, "np": t.np, "records": sum(len(v) for v in t.ranks.values()),
               "analyse_s": round(el, 1), "status": rep.status(), "trace_nodes": len(set(t.node.values())) if t.node else "",
               "findings": ";".join("%s=%d" % kv for kv in sorted(counts.items())), "cross_node": cross}
        row.update(job_columns(job, ""))
        row.update(common(job, 0))
        append(os.path.join(os.path.abspath(a.out), a.name, "analyses.csv"), row)
        print("%s %s: %s, %s, %d of them across nodes" % (a.name, run_name, rep.status(), row["findings"] or "no findings",
                                                         cross), flush=True)
    return 0


def replay(a):
    from stretto import confirm, trace
    from stretto.report import analyze
    job = load(a.out)
    apply_env(job, a.map)
    exe, args = a.cmd[0], a.cmd[1:]
    for run_name, tdir in traces(a):
        t = trace.load(tdir)
        rep = analyze(t, with_sp=a.sp)
        confirm.with_sync(t, tdir)
        if a.max:
            rep.findings = rep.findings[:a.max]
        res = confirm.confirm(rep, t.np, exe, args, timeout=a.timeout, mpi=a.mpi, only_errors=not a.all, t=t)
        for c in res:
            row = {"name": a.name, "run": run_name, "cls": c.finding.cls, "level": c.finding.level, "B": c.finding.B,
                   "cross_node": cross_node(t, c.finding), "pin": c.pin[:200], "result": c.result,
                   "pin_matched": c.pin_matched, "control": c.control, "run_valid": c.run_valid,
                   "misapplied": c.misapplied[:200], "verdict": c.verdict, "strict": c.strict}
            row.update(job_columns(job, a.map))
            row.update(common(job, a.timeout, outcome=c.verdict))
            append(os.path.join(os.path.abspath(a.out), a.name, "replays.csv"), row)
            print("%s %s [%s %s] %s -> %s, control %s: %s (strict %s)" % (
                a.name, run_name, c.finding.cls, c.finding.level, c.pin[:60], c.result, c.control or "-", c.verdict,
                c.strict or "-"), flush=True)
    return 0


# experiments/protocol/run.py and replays.py as they are, with constants of run.py and subjects.py
# set to the job's before they run: the launcher (run.LAUNCHER, Open MPI's mpirun of the image);
# with a network interface, the interface of the eager-0 configurations (subjects.EAGER0 names
# the loopback, which carries nothing between nodes); and the mapping of run.launcher_env, which
# binds every rank to a hardware thread of its own and maps by hardware thread, so that the
# ranks fill the first node's slots before the next and a program of fewer ranks than the
# allocation's slots would stay on one node: mapped instead in blocks of consecutive ranks per
# node (STRETTO_PROTOCOL_MAP, protocol_map()), each rank still bound to a hardware thread of its own;
# with STRETTO_PROTOCOL_OVERLOAD (a MUST run whose one tool process exceeds the slots of a job that
# holds the whole QOS, protocol_map) one more process than a node's slots, binding allowed to
# overload; with STRETTO_SCALED the configurations of experiments/cluster/scaled.py
PATCH = ("import os, sys; sys.path.insert(0, %r); sys.path.insert(1, %r); sys.argv[0] = os.path.join(%r, %%r); "
         "import run, subjects; run.LAUNCHER = os.environ['STRETTO_MPIRUN']; "
         "run.MUST_ROOT = os.environ.get('STRETTO_MUST_ROOT') or run.MUST_ROOT; "
         "subjects.EAGER0['OMPI_MCA_btl_tcp_if_include'] = os.environ.get('STRETTO_TCP_IF') or 'lo'; "
         "_over = {'OMPI_MCA_rmaps_base_oversubscribe': '1', 'OMPI_MCA_hwloc_base_binding_policy': "
         "'hwthread:overload-allowed'} if os.environ.get('STRETTO_PROTOCOL_OVERLOAD') else {}; "
         "_env = run.launcher_env; run.launcher_env = lambda mpi: dict(_env(mpi), "
         "OMPI_MCA_rmaps_base_mapping_policy=os.environ['STRETTO_PROTOCOL_MAP'], **_over); "
         "exec('import scaled; scaled.install(run)') if os.environ.get('STRETTO_SCALED') else None; "
         ) % (PROTOCOL, HERE, PROTOCOL)
RUN_PY = PATCH % "run.py" + "sys.exit(run.main())"
REPLAYS_PY = PATCH % "replays.py" + "import replays; sys.exit(replays.main())"
# the tools and settings of the protocol that run without the image or a build of their own
# (experiments/protocol/run.py): NINJA's library and MUST need job.sh's buildtools step first
NATIVE_TOOLS = ["plain:-", "delays:D50", "stretto:traced"]


def procs_of(np, tool):
    """The processes a run of np ranks starts: MUST's tool processes beside the ranks
    (experiments/protocol/plan.py, must_procs, as measured in the image), else the ranks."""
    if tool != "must":
        return np
    import plan
    return plan.must_procs(np)


def protocol_config(subject, config):
    import subjects as protocol_subjects
    s = protocol_subjects.subjects()[subject]
    return s, s["configs"][config]


def ranks_per_cpu():
    """The ranks the job places on each of its CPUs (STRETTO_RANKS_PER_CPU, default 1): 2 where a
    job holds half as many hardware threads as ranks, to stay within the CPUs it may ask for
    (submit-protocol.sh, MAX_CPUS)."""
    return max(1, int(os.environ.get("STRETTO_RANKS_PER_CPU") or 1))


def protocol_map(job, np, overload=False):
    """The mapping of np ranks on the job's nodes: blocks of K = ceil(np / nodes) consecutive ranks
    per node (Open MPI's ppr:K:node), so that a run spans every node. Refused when a node would get
    no rank (np at most (nodes - 1) x K) or more ranks than its slots times the job's ranks per
    CPU (ranks_per_cpu): such a run would not cross the nodes the job asked for, or would
    oversubscribe them more than the job declared (submit-protocol.sh asks for np = nodes x ranks
    per node x ranks per CPU). With overload, a node may take one process more: a MUST run whose
    one tool process the job has no CPU for within the CPUs it may ask for (submit-protocol.sh,
    MUST_OVERLOAD)."""
    n, ppn = len(job["nodes"]), job["ppn"]
    k = -(-np // n)
    slots = ppn * ranks_per_cpu()
    if k > slots + bool(overload) or (n - 1) * k >= np:
        raise SystemExit("job.py: %d ranks do not span the job's %d nodes of %d slots each: in blocks of %d a node "
                         "would have %s; ask for %d ranks as nodes x ranks per node"
                         % (np, n, slots, k, "more ranks than slots" if k > slots else "none", np))
    return "ppr:%d:node" % k


def protocol_env(job, d, np, tool=""):
    apply_env(job, "block", np)
    procs = procs_of(np, tool)
    # only MUST's own tool process may overload a node beyond the job's ranks per CPU, and only
    # where the job was submitted so
    overload = tool == "must" and procs > np and bool(os.environ.get("STRETTO_MUST_OVERLOAD"))
    os.environ["STRETTO_PROTOCOL_MAP"] = protocol_map(job, procs, overload)
    # more processes on a node than its CPUs: Open MPI may oversubscribe and bind two to a thread
    if -(-procs // len(job["nodes"])) > job["ppn"]:
        os.environ["STRETTO_PROTOCOL_OVERLOAD"] = "1"
    else:
        os.environ.pop("STRETTO_PROTOCOL_OVERLOAD", None)
    os.environ.setdefault("STRETTO_COMMIT", job["commit"])
    os.environ.setdefault("PROTOCOL_STATE", os.path.join(d, "state"))
    os.environ.setdefault("KEEP_TRACES", os.path.join(d, "keep"))


def calibrated(d, subject, config, tool, setting):
    """(T, cannot run) of a configuration's tool setting from the calibration of this job's
    protocol directory (RESULTS/<subject>/timeouts.csv, calibrate.py derive): the replays take
    the traced runs' T, as schedule.py's timeout_key gives them; (None, "") when not calibrated."""
    key = ("stretto", "traced") if tool == "stretto" else (tool, setting)
    for r in rows.read(os.path.join(d, "results", subject, "timeouts.csv")):
        if (r["config"], r["tool"], r["setting"]) == (config,) + key:
            return (int(r["T"]) if r["T"] else None), r.get("cannot_run", "")
    return None, ""


def protocol_row(job, d, np, r, table):
    import run as protocol_run
    r.update(job_columns(job, "block", np))
    rows.append(os.path.join(d, "results", r["subject"], table + ".csv"), [r], protocol_run.FIELDS + JOB_FIELDS)


def protocol_run(job, d, args, row):
    return subprocess.run([sys.executable, "-c", RUN_PY, "run"] + args + ["--row", row, "--outputs", os.path.join(d, "outputs")])


def protocol(a):
    """One run of experiments/protocol/run.py on the job's nodes, as the campaign runs it on one
    node: every rank on a hardware thread of its own, in blocks of consecutive ranks per node
    (protocol_map). Without --timeout among run.py's arguments, the run takes the T of the job's
    calibration (protocol-calibrate), and a setting the calibration found unable to run
    (amendment 34) gets the row that says so, as schedule.py writes it, with nothing run. The row
    lands in OUT/protocol/results/<subject>/<tool>[-<setting>].csv with the job's columns, where
    protocol-replays (replays.py) finds the traced runs."""
    job = load(a.out)
    d = os.path.join(os.path.abspath(a.out), "protocol")
    ap = argparse.ArgumentParser()
    for k in ("subject", "config", "version", "tool", "setting"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--run", type=int, required=True)
    ap.add_argument("--timeout", type=int, default=0)
    known, _ = ap.parse_known_args(a.cmd)
    s, c = protocol_config(known.subject, known.config)
    protocol_env(job, d, c["np"], known.tool)
    table = known.tool if known.setting == "-" else "%s-%s" % (known.tool, known.setting)
    tag = re.sub(r"[^A-Za-z0-9._=-]+", "_", "-".join(x.lstrip("-") for x in a.cmd))
    row = os.path.join(d, "rows", tag + ".json")
    cmd = list(a.cmd)
    if not known.timeout:
        t, cannot = calibrated(d, known.subject, known.config, known.tool, known.setting)
        if cannot:
            r = {"subject": known.subject, "config": known.config, "np": c["np"], "mpi": c["mpi"],
                 "version": known.version, "label": "", "tool": known.tool, "setting": known.setting, "run": known.run,
                 "result": "CANNOT-RUN", "seconds": 0, "says": "", "symptom": False, "reported": False,
                 "failure": cannot, "detail": ""}
            r.update(rows.common(0, commit=job["commit"], category="cannot-run"))
            protocol_row(job, d, c["np"], r, table)
            print("%s %s %s %s %s run %d: %s" % (known.subject, known.config, known.version, known.tool, known.setting,
                                                 known.run, cannot), flush=True)
            return 0
        if t is None:
            raise SystemExit("job.py: no calibrated T for %s %s %s %s in %s (run protocol-calibrate first, or give "
                             "--timeout)" % (known.subject, known.config, known.tool, known.setting,
                                             os.path.join(d, "results", known.subject, "timeouts.csv")))
        cmd += ["--timeout", str(t)]
    p = protocol_run(job, d, cmd, row)
    if p.returncode == 0 and os.path.exists(row):
        if "--defer-analysis" in cmd and known.tool == "stretto":
            # the row without its analysis waits for protocol-analyses, which completes it
            # (run.py analyse-row) and only then adds it to the table
            os.replace(row, row[:-len(".json")] + DEFERRED)
            return 0
        with open(row) as fh:
            protocol_row(job, d, c["np"], json.load(fh), table)
    return p.returncode


DEFERRED = ".deferred.json"


def deferred_rows(d, subject, config):
    """The deferred rows of a configuration's traced runs (protocol --defer-analysis), in the
    order of version and run: [(path of the deferred row, path of the complete row)]."""
    rdir = os.path.join(d, "rows")
    out = []
    for f in sorted(os.listdir(rdir)) if os.path.isdir(rdir) else []:
        if not f.endswith(DEFERRED):
            continue
        with open(os.path.join(rdir, f)) as fh:
            r = json.load(fh)
        if (r["subject"], r["config"]) == (subject, config):
            out.append(((r["version"], int(r["run"])), os.path.join(rdir, f),
                        os.path.join(rdir, f[:-len(DEFERRED)] + ".analysed.json")))
    return [(x, y) for _, x, y in sorted(out)]


def protocol_analyses(a):
    """The analyses of a configuration's deferred traced runs, in parallel over every node of the
    job, after its counted runs (RULE.md amendment 14's deferral, on the job's own threads as
    amendment 9 has them, so that the job's processors do not wait for one analysis at a time):
    one worker per node (protocol-analyses-worker) runs run.py analyse-row on its share, at most
    --per-node at once; each analysis keeps the campaign's budget (run.py ANALYSIS_TIMEOUT). Then
    the complete rows, in the order of version and run, are added to the traced runs' table."""
    job = load(a.out)
    d = os.path.join(os.path.abspath(a.out), "protocol")
    s, c = protocol_config(a.subject, a.config)
    todo = [x for x, y in deferred_rows(d, a.subject, a.config) if not os.path.exists(y)]
    per = a.per_node or max(1, job["ppn"] // max(1, a.weight))
    print("%s %s: %d deferred analyses, %d nodes, at most %d at once on each" % (a.subject, a.config, len(todo),
                                                                                 len(job["nodes"]), per), flush=True)
    if todo:
        apply_env(job, "node")
        lst = os.path.join(d, "rows", "analyses-%s-%s.txt" % (a.subject, a.config))
        with open(lst, "w") as fh:
            fh.writelines(x + "\n" for x in todo)
        # one worker on each node, unbound (it starts its analyses itself); the node's own /tmp
        # unpacks the traces
        n = min(len(job["nodes"]), len(todo))
        p = subprocess.run([job["mpirun"], "-np", str(n), "--map-by", "node", "--bind-to", "none",
                            "-x", "STRETTO_SCALED=" + os.environ.get("STRETTO_SCALED", ""),
                            sys.executable, os.path.abspath(__file__), "protocol-analyses-worker", "--out", a.out,
                            "--subject", a.subject, "--config", a.config, "--list", lst, "--per-node", str(per)],
                           stdin=subprocess.DEVNULL)
        if p.returncode:
            print("job.py: a worker of the analyses ended with status %d" % p.returncode, file=sys.stderr, flush=True)
    done = 0
    for x, y in deferred_rows(d, a.subject, a.config):
        if os.path.exists(y):
            with open(y) as fh:
                protocol_row(job, d, c["np"], json.load(fh), "stretto-traced")
            os.replace(x, x[:-len(DEFERRED)] + ".deferred-done.json")
            done += 1
    left = len(deferred_rows(d, a.subject, a.config))
    print("%s %s: %d rows complete, %d not analysed" % (a.subject, a.config, done, left), flush=True)
    return 1 if left else 0


def protocol_analyses_worker(a):
    """One node's share of protocol-analyses: the deferred rows i of the list with i mod workers =
    this worker's rank (Open MPI's OMPI_COMM_WORLD_RANK), --per-node at a time."""
    from concurrent.futures import ThreadPoolExecutor
    job = load(a.out)
    d = os.path.join(os.path.abspath(a.out), "protocol")
    s, c = protocol_config(a.subject, a.config)
    rank, size = int(os.environ.get("OMPI_COMM_WORLD_RANK", 0)), int(os.environ.get("OMPI_COMM_WORLD_SIZE", 1))
    with open(a.list) as fh:
        mine = [x for i, x in enumerate(fh.read().split()) if i % size == rank]
    protocol_env(job, d, c["np"])
    tmp = os.path.join(os.environ.get("STRETTO_NODE_TMP", "/tmp"), "stretto-analyses-%s" % job["job"])
    os.makedirs(tmp, exist_ok=True)
    env = dict(os.environ, TMPDIR=tmp)

    def one(x):
        y = x[:-len(DEFERRED)] + ".analysed.json"
        p = subprocess.run([sys.executable, "-c", RUN_PY, "analyse-row", "--deferred", x, "--row", y + ".part"],
                           env=env, stdin=subprocess.DEVNULL)
        if p.returncode == 0 and os.path.exists(y + ".part"):
            os.replace(y + ".part", y)
        return p.returncode
    with ThreadPoolExecutor(max_workers=max(1, a.per_node)) as ex:
        rcs = list(ex.map(one, mine))
    shutil.rmtree(tmp, ignore_errors=True)
    print("%s: %d analyses, %d failed" % (os.uname().nodename, len(mine), sum(1 for r in rcs if r)), flush=True)
    return 1 if any(rcs) else 0


def protocol_calibrate(a):
    """The timeout calibration of the campaign (RULE.md Section 2.1, amendments 5 and 34) on the
    job's nodes, as schedule.py runs a configuration's "<subject>/calibrate" block on one node:
    for each tool setting, --runs runs of the fixed version (run.py --calibration: a traced run's
    trace is neither kept nor analysed) at most CALIBRATION_CAP seconds each, none after the
    first STOP_AFTER if those all reached the cap; their rows in OUT/protocol/results/<subject>/
    calibrate.csv. Then calibrate.py derive writes the subject's timeouts.csv, which the protocol
    and protocol-replays steps read."""
    import calibrate
    job = load(a.out)
    d = os.path.join(os.path.abspath(a.out), "protocol")
    s, c = protocol_config(a.subject, a.config)
    cap = a.cap or calibrate.CALIBRATION_CAP
    for ts in a.tools:
        tool, _, setting = ts.partition(":")
        protocol_env(job, d, c["np"], tool)
        secs = []
        for i in range(1, a.runs + 1):
            if calibrate.stopped(secs, cap):
                print("%s %s %s %s: its first %d calibration runs reached the %d s cap; no more (amendment 34)"
                      % (a.subject, a.config, tool, setting, calibrate.STOP_AFTER, cap), flush=True)
                break
            args = ["--subject", a.subject, "--config", a.config, "--version", "fix", "--tool", tool, "--setting", setting,
                    "--run", str(i), "--timeout", str(cap), "--calibration"]
            row = os.path.join(d, "rows", "calibrate-%s-%s-%s-%s-%d.json" % (a.subject, a.config, tool, setting, i))
            p = protocol_run(job, d, args, row)
            if p.returncode or not os.path.exists(row):
                return p.returncode or 1
            with open(row) as fh:
                r = json.load(fh)
            secs.append(float(r["seconds"]) if r["result"] != "KILLED" else float(cap))
            protocol_row(job, d, c["np"], r, "calibrate")
    p = subprocess.run([sys.executable, os.path.join(PROTOCOL, "calibrate.py"), "derive", "--results",
                        os.path.join(d, "results"), "--subjects", a.subject, "--runs", str(a.runs)])
    return p.returncode


def protocol_prereq(a):
    """The uncounted runs a configuration's NINJA and MUST cells start from, before its
    calibration, as schedule.py orders them on one machine, each at the calibration's cap:
    NINJA's learning run of each version, whose files the application-centric runs (the
    calibration's too) start from, when --tools has ninja:app; MUST's warm-up, its first run per
    process count and library, which builds the layout the counted runs take (RULE.md amendment 6),
    when --tools has a MUST setting. run.py retries a learning run up to three times; a version none
    of whose tries finished gets application-centric rows that say NO-LEARNING-RUN, as on one
    machine."""
    import calibrate
    job = load(a.out)
    d = os.path.join(os.path.abspath(a.out), "protocol")
    s, c = protocol_config(a.subject, a.config)
    cap = a.cap or calibrate.CALIBRATION_CAP
    todo = []
    if "ninja:app" in a.tools:
        todo += [("ninja", "learn", v, "ninja-learn") for v in ("bug", "fix")]
    if any(t.startswith("must:") for t in a.tools):
        todo.append(("must", "warmup", "fix", "must-warmup"))
    for tool, setting, version, table in todo:
        protocol_env(job, d, c["np"], tool)
        args = ["--subject", a.subject, "--config", a.config, "--version", version, "--tool", tool, "--setting", setting,
                "--run", "0", "--timeout", str(cap)]
        row = os.path.join(d, "rows", "prereq-%s-%s-%s-%s-%s.json" % (a.subject, a.config, tool, setting, version))
        p = protocol_run(job, d, args, row)
        if p.returncode or not os.path.exists(row):
            return p.returncode or 1
        with open(row) as fh:
            r = json.load(fh)
        protocol_row(job, d, c["np"], r, table)
        print("%s %s %s %s %s: %s%s" % (a.subject, a.config, version, tool, setting, r["result"],
                                        " (%s)" % r["failure"] if r.get("failure") else ""), flush=True)
    return 0


def protocol_replays(a):
    """The replays of the campaign (experiments/protocol/replays.py, unchanged) for the traced
    runs the protocol step made: enumerate the distinct alternatives of their pins, then replay
    the first --max of them (all: replays.py's sample of at most 40), each with its control, on
    the job's nodes in the protocol step's placement (stretto.confirm takes the job's launcher
    from STRETTO_MPIRUN), at the traced runs' T unless --timeout gives one."""
    job = load(a.out)
    d = os.path.join(os.path.abspath(a.out), "protocol")
    s, c = protocol_config(a.subject, a.config)
    protocol_env(job, d, c["np"])
    timeout = a.timeout
    if not timeout:
        timeout, cannot = calibrated(d, a.subject, a.config, "stretto", "replay")
        if cannot or timeout is None:
            print("%s %s: no replays (%s)" % (a.subject, a.config, cannot or "the traced runs have no calibrated T"),
                  flush=True)
            return 0 if cannot else 1
    res = os.path.join(d, "results")
    rdir = os.path.join(d, "rows")
    p = subprocess.run([sys.executable, "-c", REPLAYS_PY, "enumerate", "--subject", a.subject, "--config", a.config,
                        "--results", res, "--row", os.path.join(rdir, "enumerate-%s-%s.json" % (a.subject, a.config))])
    if p.returncode:
        return p.returncode
    import replays as protocol_replays_mod
    alts = rows.read(protocol_replays_mod.alternatives_path(res, a.subject, a.config))
    rc = 0
    for alt in alts[:a.max or None]:
        k = int(alt["index"])
        row = os.path.join(rdir, "replay-%s-%s-%d.json" % (a.subject, a.config, k))
        p = subprocess.run([sys.executable, "-c", REPLAYS_PY, "replay", "--subject", a.subject, "--config", a.config,
                            "--index", str(k), "--timeout", str(timeout), "--results", res, "--row", row,
                            "--outputs", os.path.join(d, "outputs")])
        rc = rc or p.returncode
        if p.returncode == 0:
            with open(row) as fh:
                protocol_row(job, d, c["np"], json.load(fh), "stretto-replay")
    return rc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="step", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--out", required=True)
    s.add_argument("--launcher", choices=["srun", "mpirun"], default="srun")
    s.add_argument("--pmi", choices=["pmix", "pmi2"], default="pmix", help="srun --mpi (launcher srun)")
    s.add_argument("--runtime", choices=["apptainer", "native"], default="apptainer")
    s.add_argument("--sif", default="", help="the image (runtime apptainer); its sha256 is recorded")
    s.add_argument("--binds", default="", help="apptainer --bind: the shared and node-local directories, comma-separated")
    s.add_argument("--mpirun", default="", help="the MPI's mpirun (launcher mpirun; default: mpirun on PATH)")
    s.add_argument("--mpich-prefix", default="", help="runtime native: the MPICH of experiments/cluster/mpich.sh "
                   "(default MPICH_PREFIX, else ~/opt/mpich-4.2.0-ubuntu)")
    s.add_argument("--local", default="", help="node-local directory for traces (default STRETTO_LOCAL, else /tmp)")
    s.add_argument("--net", default="", help="the network interface or subnet (a.b.c.d/n) of MPI's TCP "
                   "transport between nodes")
    s.add_argument("--hosts", default="", help="outside Slurm: the host list")
    s.add_argument("--ppn", type=int, default=0, help="ranks per node (default: Slurm's tasks per node)")
    e = sub.add_parser("env")
    e.add_argument("--out", required=True)
    e.add_argument("--map", default="node", choices=["node", "slot", "block"])
    e.add_argument("--np", type=int, default=0)
    e.add_argument("--bind", default="core", choices=["core", "hwthread", "overload", "none"])
    for name in ("bimpl", "run", "analyse", "replay", "protocol", "protocol-calibrate", "protocol-replays", "protocol-prereq",
                 "protocol-analyses", "protocol-analyses-worker"):
        p = sub.add_parser(name)
        p.add_argument("--out", required=True)
        if name in ("protocol-calibrate", "protocol-replays", "protocol-prereq", "protocol-analyses",
                    "protocol-analyses-worker"):
            p.add_argument("--subject", required=True)
            p.add_argument("--config", required=True)
        if name in ("protocol-analyses", "protocol-analyses-worker"):
            p.add_argument("--per-node", type=int, default=0, help="analyses at once on a node (default: the job's "
                           "tasks per node over --weight)")
        if name == "protocol-analyses":
            p.add_argument("--weight", type=int, default=1, help="the tasks' memory one analysis needs (the job's "
                           "memory is per task)")
        if name == "protocol-analyses-worker":
            p.add_argument("--list", required=True, help="the deferred rows, one per line")
        if name in ("protocol-calibrate", "protocol-prereq"):
            p.add_argument("--tools", nargs="+", default=NATIVE_TOOLS, metavar="TOOL:SETTING",
                           help="the tool settings to calibrate, or whose prerequisites to run (default: %s)"
                           % " ".join(NATIVE_TOOLS))
            p.add_argument("--cap", type=int, default=0, help="a calibration or prerequisite run's limit (default "
                           "calibrate.py's CALIBRATION_CAP, 1 800 s; less only for a smoke test)")
        if name == "protocol-calibrate":
            p.add_argument("--runs", type=int, default=10, help="calibration runs per setting (RULE.md 2.1: 10; fewer "
                           "only for a smoke test)")
        if name == "protocol-replays":
            p.add_argument("--timeout", type=int, default=0, help="a replay's limit (default: the calibrated T of "
                           "the traced runs)")
            p.add_argument("--max", type=int, default=0, help="replay the first K alternatives only")
        if name in ("bimpl", "run", "replay"):
            p.add_argument("--mpi", default="openmpi", choices=["openmpi", "mpich"])
            # b_impl.py's: the seconds after which an exchange counts as hung
            p.add_argument("--timeout", type=int, default=10 if name == "bimpl" else 60)
            p.add_argument("--map", default="node", choices=["node", "slot", "block"])
            p.add_argument("--bind", default="core", choices=["core", "hwthread", "overload", "none"],
                           help="Open MPI's binding: hwthread when a node runs more ranks than it has cores, "
                           "overload when more than its CPUs (two ranks a hardware thread)")
        if name in ("run", "analyse", "replay"):
            p.add_argument("--name", required=True)
            p.add_argument("--sp", action="store_true", help="run the single-path explorer too")
        if name == "run":
            p.add_argument("--tool", required=True, choices=["plain", "traced", "delays"])
            p.add_argument("--np", type=int, required=True)
            p.add_argument("--runs", type=int, default=1)
            p.add_argument("--ok", default="", help="a regular expression a correct run's output matches")
            p.add_argument("--cwd", default="", help="the program's working directory (default: the run's own)")
            p.add_argument("--env", action="append", default=[], metavar="NAME=VALUE",
                           help="give every rank this variable (mpirun -x)")
            p.add_argument("--keep-traces", type=int, default=0,
                           help="traced: collect the traces of the first K runs that every rank traced; the others are timed "
                           "and removed (0: every run's; -1: none, each trace measured on its nodes and removed)")
            p.add_argument("--first", type=int, default=1, help="the number of the first run (runs of one tool "
                           "interleaved with another's, one at a time)")
            p.add_argument("--timed", default="", help="a regular expression whose first group is the seconds of one of the "
                           "program's timed sections in its output; their sum is the row's timed_s, and every traced "
                           "run's trace is measured on its nodes (trace_bytes, trace_records)")
        if name == "replay":
            p.add_argument("--all", action="store_true", help="also replay informational findings")
            p.add_argument("--max", type=int, default=0, help="at most this many findings per trace")
        if name in ("run", "replay", "protocol"):
            p.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    if getattr(a, "cmd", None) and a.cmd[0] == "--":
        a.cmd = a.cmd[1:]
    return {"setup": setup, "env": env, "bimpl": bimpl, "run": run, "analyse": analyse, "replay": replay, "protocol": protocol,
            "protocol-calibrate": protocol_calibrate, "protocol-replays": protocol_replays,
            "protocol-prereq": protocol_prereq, "protocol-analyses": protocol_analyses,
            "protocol-analyses-worker": protocol_analyses_worker}[a.step](a)


if __name__ == "__main__":
    sys.exit(main())
