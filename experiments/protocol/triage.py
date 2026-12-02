#!/usr/bin/env python3
"""What a user sees in the uniform campaign's reports, without knowing the bug, and a triage rule
a user could apply (a declared addition of 3 Dec 2026, made after the campaign: README.md beside
this file, "What a user sees, and a triage rule").

The campaign's rows (results/<subject>/stretto-traced.csv) count every finding of each traced
run's analysis by class and level, and whether the subject's classifier names the bug: a finding
of the bug's class at the bug's site (RULE.md, Section 3). Counting F that way presupposes the
bug. This script analyses each kept trace again, as run.py analysed it (the subject's explorer
setting and classifier), and records for every finding the call site a user would look at: the
site of the call whose outcome the finding changes (the probe of a probe alternative, the test
of a test flip, the receive of a message race or deadlock, the Waitany/Waitsome of a completion
order), and, where there is one, the site of the send it would take. A trace whose findings or
classifier count differ from its campaign row's is marked (`same`), so the report analysed here
is the campaign's.

  triage.py run --traces DIR --out FILE.jsonl --jobs N [--timeout S] [--subjects RE]
      [--configs RE] [--versions bug,fix]
  triage.py one --subject S --version V --archive A.tar.xz
  triage.py symbolize FILE.jsonl ... --map PREFIX=DIR ... --out SITES.csv
  triage.py summary FILE.jsonl ... --sites SITES.csv [--replays-dir RESULTS] --outdir DIR [--commit C]
  triage.py threads --reports DIR --outdir DIR [--commit C]

DIR of `run` is the campaign's KEEP_TRACES directory (DIR/protocol/<subject>/<config>/<version>/
<archive>.tar.xz). `run` resumes: a trace already in FILE.jsonl is skipped. `symbolize` names
each site in the source with addr2line, as stretto.sites does, reading the objects the traces
name through --map (the containers' /w is the repository copy that ran the campaign). `summary`
writes the tables of README.md's section, each row with the commit of this code: traces.csv (per
traced run: findings by level, the classes, the bug's class, the error classes, distinct sites,
whether the bug's site is among them), sites.csv (per configuration, version and site of the
predicted findings: traces, findings, classes, the bug's site or not, reported by T), triage.csv
(T and T-err per configuration and version, with their cost), fixclass.csv (the fixes' findings
of the bug's class: at the bug's function, elsewhere) and named.csv (the classifier's findings,
by class, level and site). `threads` writes threads-traces.csv, threads-sites.csv and
threads-triage.csv the same way.

The bug's site. On the version with the bug it is the call site of a finding the classifier
names. The fix is another build, so its offsets differ: there a site counts as the bug's when it
is the same object and offset (a library both versions load) or when addr2line puts it in a
function, by name, that holds a site of a named finding in the subject's traces of the bug.

The triage rule T (declared 3 Dec 2026, before it was computed; post hoc, since the data
existed): a user who has n traced runs of one configuration
  1. keeps the predicted findings (every level but "observed", which describes the run that
     happened and is already visible in it);
  2. groups them by the site of the call whose outcome changes;
  3. reports a site if it has a finding in at least half of the n traces (k = ceil(n/2));
  4. inspects each reported site, most traces first, and confirms it with one forced replay of
     one of its alternatives.
Its cost is the number of reported sites (sites to inspect, replays to run), and replay time is
estimated from the campaign's replay rows of the configuration (replay and control seconds). Its
result is whether the bug's site is among the reported sites on the bug's version, and how many
sites it reports on the fix, where every reported site is a false lead unless a replay shows
otherwise. Declared with it, as a sensitivity row: T-err, the same rule over the tool's own error
classes only (report.ERROR_CLASSES, those that make the command line's exit status 1), the
warnings (1b, 1f, probe alternatives, flag flips, completion orders) left out.

The thread bugs' traced runs (`threads`) are read from the reports their campaign kept, which
name each finding's site; their traces were not kept."""
import argparse
import collections
import csv
import glob
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "analysis"))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
sys.path.insert(0, os.path.join(ROOT, "experiments", "protocol"))
csv.field_size_limit(1 << 30)
RESULTS = os.path.join(ROOT, "experiments", "protocol", "results")
NODE = re.compile(r"\br(\d+)#(\d+)")
AT = re.compile(r"\brank (\d+) #(\d+)")


# ------------------------------------------------------------------ one trace

def change_point(t, f):
    """(rank, record) of the call whose outcome the finding changes, or None: the probe, the
    test of a test flip, the receive, the Waitany/Waitsome named in a completion-order finding's
    title, the first call of an observed cycle, the send of a finding that has only a send."""
    if f.probe is not None and f.probe in t.probes:
        p = t.probes[f.probe]
        return p.rank, p.idx
    if f.event is not None:
        return tuple(f.event)
    if f.recv is not None and f.recv in t.recvs:
        r = t.recvs[f.recv]
        return r.rank, r.idx
    m = AT.search(f.title or "")
    if m:
        return int(m.group(1)), int(m.group(2))
    for text in [f.title or ""] + list(f.detail or []):
        m = NODE.search(text)
        if m:
            return int(m.group(1)), int(m.group(2))
    if f.send is not None and f.send in t.sends:
        s = t.sends[f.send]
        return s.rank, s.idx
    return None


BINDING = re.compile(r"/lib(mpichfort|mpi_mpifh|mpi_usempi\w*)\.so")


def site_key(t, point, tag=None):
    """'object+0xoffset' of a call, the same in every process of the run; '' without one. The
    tracer records the return address of the MPI call, which for a Fortran program is inside the
    MPI library's Fortran binding: every receive of NPB MG and of Quantum ESPRESSO has one of a
    few sites there. Such a site is told apart by the call's tag (' tag=N'), the nearest a user
    has to a site in these reports."""
    if point is None:
        return ""
    s = t.site_of(*point)
    if s is None:
        return ""
    key = "%s+%#x" % s
    if tag is not None and BINDING.search(s[0]):
        key += " tag=%d" % tag
    return key


def tag_of(t, f):
    """The tag of the probe or receive whose outcome the finding changes, or None."""
    if f.probe is not None and f.probe in t.probes:
        return t.probes[f.probe].tag
    if f.recv is not None and f.recv in t.recvs:
        return t.recvs[f.recv].tag
    return None


def one(a) -> int:
    """One trace: its findings grouped by (class, level, site, partner site), as one JSON line."""
    from stretto import trace
    from stretto.report import analyze
    import subjects as subjects_mod
    s = subjects_mod.subjects()[a.subject]
    d = tempfile.mkdtemp(prefix="triage-")
    try:
        with tarfile.open(a.archive) as tf:
            tf.extractall(d, filter="data")
        subdirs = [os.path.join(d, x) for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))]
        t = trace.load(subdirs[0] if subdirs else d)
        t0 = time.monotonic()
        rep = analyze(t, with_sp=s["sp"])
        el = time.monotonic() - t0
        cls = s["stretto"][a.version] if isinstance(s["stretto"], dict) else s["stretto"]
        found = cls(t, rep)
        named = {id(f) for f in found}
        groups = collections.Counter()
        named_n = collections.Counter()
        for f in rep.findings:
            here = site_key(t, change_point(t, f), tag_of(t, f))
            there = ""
            if f.send is not None and f.send in t.sends:
                sd = t.sends[f.send]
                there = site_key(t, (sd.rank, sd.idx), sd.tag)
            k = (f.cls, f.level, here, there)
            groups[k] += 1
            named_n[k] += id(f) in named
        counts = collections.Counter("%s/%s" % (f.cls, f.level) for f in rep.findings)
        out = {"records": sum(len(v) for v in t.ranks.values()), "seconds": round(el, 1),
               "status": "complete" if not rep.degraded else "degraded: " + ",".join(x for x, _ in rep.degraded),
               "findings": ";".join("%s=%d" % kv for kv in sorted(counts.items())), "bug": len(found),
               "bug_matched": sum(named_n.values()),
               "groups": [[c, lv, h, th, n, named_n[(c, lv, h, th)]] for (c, lv, h, th), n in sorted(groups.items())]}
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(out))
    return 0


def run(a) -> int:
    import concurrent.futures as cf
    import generic_recheck as gr
    todo = gr.plan(a.subjects, a.versions.split(","), 0, a.configs)
    done = set()
    if os.path.exists(a.out):
        with open(a.out) as fh:
            for line in fh:
                x = json.loads(line)
                done.add((x["subject"], x["config"], x["version"], x["archive"]))
    todo = [r for r in todo if (r["subject"], r["config"], r["version"], r["archive"]) not in done]
    todo.sort(key=lambda r: -(r["analyse_s"] or 0))
    print(f"{len(todo)} traces to analyse ({len(done)} done)", flush=True)

    def job(r):
        cmd = [sys.executable, os.path.abspath(__file__), "one", "--subject", r["subject"], "--version", r["version"],
               "--archive", gr.archive_path(a.traces, r)]
        t0 = time.monotonic()
        p = subprocess.run(["/usr/bin/timeout", "-k", "10", str(a.timeout)] + cmd, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True)
        if p.returncode == 0:
            res = json.loads(p.stdout.strip().splitlines()[-1])
        elif p.returncode in (124, 137):
            res = {"status": "unfinished"}
        else:
            res = {"status": "failed rc=%d: %s" % (p.returncode, (p.stderr.strip().splitlines() or [""])[-1][:300])}
        res["wall"] = round(time.monotonic() - t0, 1)
        return r, res

    with cf.ThreadPoolExecutor(a.jobs) as ex, open(a.out, "a") as out:
        for n, fut in enumerate(cf.as_completed([ex.submit(job, r) for r in todo]), 1):
            r, res = fut.result()
            out.write(json.dumps({**{k: r[k] for k in ("subject", "config", "version", "run", "archive")},
                                  "campaign_findings": r["findings"], "campaign_bug": r["bug"],
                                  "campaign_analyse_s": r["analyse_s"], **res}) + "\n")
            out.flush()
            print(f"[{n}/{len(todo)}] {r['subject']} {r['config']} {r['version']} {r['archive']}: "
                  f"{res['status']} {res.get('wall')} s", flush=True)
    return 0


# ------------------------------------------------------------------ names of sites

def load(paths):
    rows = []
    for path in paths:
        with open(path) as fh:
            rows.extend(json.loads(line) for line in fh)
    return rows


def symbolize(a) -> int:
    """sites.csv: every site of the traces' findings with its function and source line."""
    maps = [m.split("=", 1) for m in a.map]
    keys = set()
    for x in load(a.inputs):
        for _, _, h, th, _, _ in x.get("groups", []):
            keys.update(k for k in (h, th) if k)
    by_obj = collections.defaultdict(set)
    full = collections.defaultdict(set)
    for k in keys:
        obj, off = k.split(" tag=")[0].rsplit("+", 1)
        by_obj[obj].add(int(off, 16))
        full[(obj, int(off, 16))].add(k)
    rows = []
    for obj, offs in sorted(by_obj.items()):
        local = next((os.path.join(d, obj[len(p):].lstrip("/")) for p, d in maps if obj.startswith(p)), obj)
        offs = sorted(offs)
        names = {}
        if os.path.exists(local):
            dyn = _is_dyn(local)
            for i in range(0, len(offs), 500):
                chunk = offs[i:i + 500]
                # the address inside the call instruction; a fixed-address executable's offsets are
                # its addresses already (site_of subtracts its load address, which is then 0)
                pcs = [hex(o - 1) for o in chunk]
                out = subprocess.run(["addr2line", "-f", "-C", "-e", local] + pcs, stdout=subprocess.PIPE,
                                     universal_newlines=True).stdout.split("\n")
                for j, o in enumerate(chunk):
                    fn, loc = out[2 * j], out[2 * j + 1]
                    names[o] = ("" if fn == "??" else fn, "" if loc.startswith("??") else loc.split(" (")[0])
        for o in offs:
            fn, loc = names.get(o, ("", ""))
            for k in sorted(full[(obj, o)]):
                rows.append({"site": k, "object": obj, "offset": "%#x" % o, "function": fn,
                             "location": loc, "object_found": os.path.exists(local)})
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} sites in {len(by_obj)} objects, {sum(1 for r in rows if r['function'])} named", flush=True)
    return 0


def _is_dyn(obj):
    with open(obj, "rb") as fh:
        head = fh.read(18)
    return head[:4] == b"\x7fELF" and int.from_bytes(head[16:18], "little") == 3


# ------------------------------------------------------------------ tables

PREDICTED = ("L1", "L1+SP", "L1+L", "L2")
from stretto.report import ERROR_CLASSES  # noqa: E402  (the classes that make the CLI's exit status 1)


def short(fn):
    """A function's name without its arguments (the first parenthesis outside template brackets)
    and clone suffixes, as the bug's site is compared across builds."""
    fn = re.sub(r" \[clone [^]]*\]", "", (fn or "").replace("(anonymous namespace)", "{anonymous}"))
    depth = 0
    for i, ch in enumerate(fn):
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif ch == "(" and depth == 0 and not fn[:i].endswith("operator"):
            return fn[:i].strip()
    return fn.strip()


def replay_seconds(results, subject, config):
    """(median seconds of one replay with its control, rows) of the configuration's campaign replays."""
    path = os.path.join(results, subject, "replay.csv")
    if not os.path.exists(path):
        return None, 0
    secs = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            if r["superseded"] or r["config"] != config or r["setting"] != "replay":
                continue
            try:
                d = json.loads(r["detail"] or "{}")
            except ValueError:
                continue
            s = 0.0
            for role in ("replay", "control"):
                x = d.get(role) or {}
                s += float(x.get("seconds") or 0)
            secs.append(s if s else float(r["seconds"] or 0))
    return (statistics.median(secs) if secs else None), len(secs)


def summary(a) -> int:
    import campaign as C
    import provenance
    commit = a.commit or provenance.code_commit()
    rows = load(a.inputs)
    names = {}
    with open(a.sites) as fh:
        for r in csv.DictReader(fh):
            names[r["site"]] = (short(r["function"]), r["location"])
    tables = C.plan_tables()
    order = {s: i for i, (s, _, _) in enumerate(C.BUGS)}
    label = {s: lab for s, _, lab in C.BUGS}

    # the bug's site: the sites (and, across builds, the functions) of the named findings
    bug_sites = collections.defaultdict(set)
    bug_funcs = collections.defaultdict(set)
    for x in rows:
        if x["version"] != "bug":
            continue
        for c, lv, h, th, n, nm in x.get("groups", []):
            if nm and h:
                bug_sites[x["subject"]].add(h)
                if names.get(h, ("", ""))[0] and not BINDING.search(h):
                    bug_funcs[x["subject"]].add(names[h][0])

    def at_bug(subject, version, h):
        """Whether site h is the bug's: a site of a named finding (the same object and offset, and
        tag in a Fortran binding, which both versions share), or, in another build, a site in a
        function that holds one."""
        if not h:
            return False
        if h in bug_sites[subject]:
            return True
        fn = names.get(h, ("", ""))[0]
        return version == "fix" and bool(fn) and not BINDING.search(h) and fn in bug_funcs[subject]

    def of_class(subject, c, lv):
        return C.of_bug_class(subject, "%s/%s" % (c, lv))

    os.makedirs(a.outdir, exist_ok=True)
    # -------- per trace
    tr_rows = []
    for x in sorted(rows, key=lambda x: (order.get(x["subject"], 99), x["config"], x["version"], int(x["run"]))):
        g = x.get("groups") or []
        ok = "groups" in x
        lev = collections.Counter()
        for c, lv, h, th, n, nm in g:
            lev[lv] += n
        sites_all = {h for c, lv, h, th, n, nm in g if h}
        sites_pred = {h for c, lv, h, th, n, nm in g if h and lv in PREDICTED}
        pairs_pred = {(h, th) for c, lv, h, th, n, nm in g if h and lv in PREDICTED}
        cls_sites = {h for c, lv, h, th, n, nm in g if h and of_class(x["subject"], c, lv)}
        no_site = sum(n for c, lv, h, th, n, nm in g if not h)
        tr_rows.append({
            "subject": x["subject"], "config": x["config"],
            "table": tables.get((x["subject"], x["config"]), ""), "version": x["version"], "run": x["run"],
            "archive": x["archive"], "status": x.get("status", ""),
            "same": ok and x.get("findings") == x["campaign_findings"] and x.get("bug") == x["campaign_bug"],
            "findings": sum(lev.values()) if ok else "",
            "L1": lev["L1"], "L1+SP": lev["L1+SP"], "L1+L": lev["L1+L"], "L2": lev["L2"], "observed": lev["observed"],
            "by_class": x.get("findings", ""),
            "bug_class": sum(n for c, lv, h, th, n, nm in g if of_class(x["subject"], c, lv)),
            # the command line's exit status 1: a finding of an error class at any level
            "error_class": sum(n for c, lv, h, th, n, nm in g if c in ERROR_CLASSES),
            "error_classes": ";".join(sorted({"%s/%s" % (c, lv) for c, lv, h, th, n, nm in g if c in ERROR_CLASSES})),
            "named": x.get("bug", ""),
            "sites": len(sites_all), "predicted_sites": len(sites_pred), "predicted_site_pairs": len(pairs_pred),
            "bug_class_sites": len(cls_sites), "without_site": no_site,
            "bug_site_reported": any(at_bug(x["subject"], x["version"], h) for h in sites_all),
            "bug_class_at_bug_site": any(at_bug(x["subject"], x["version"], h) for h in cls_sites),
            "bug_class_elsewhere": any(not at_bug(x["subject"], x["version"], h) for h in cls_sites),
            "seconds": x.get("seconds", ""), "commit": commit})
    _write(os.path.join(a.outdir, "traces.csv"), tr_rows)

    # -------- per configuration, version and site (predicted findings), and the triage rule T
    per = collections.defaultdict(lambda: collections.defaultdict(lambda: dict(traces=set(), err_traces=set(), findings=0,
                                                                               named=0, classes=collections.Counter())))
    ntr = collections.Counter()
    for x in rows:
        if "groups" not in x:
            continue
        key = (x["subject"], x["config"], x["version"])
        ntr[key] += 1
        for c, lv, h, th, n, nm in x["groups"]:
            if lv not in PREDICTED:
                continue
            e = per[key][h]
            e["traces"].add(x["archive"])
            if c in ERROR_CLASSES:
                e["err_traces"].add(x["archive"])
            e["findings"] += n
            e["named"] += nm
            e["classes"]["%s/%s" % (c, lv)] += n
    site_rows, tri_rows = [], []
    for key in sorted(per, key=lambda k: (order.get(k[0], 99), k[1], k[2])):
        subject, config, version = key
        n = ntr[key]
        k = math.ceil(n / 2)
        ranked = sorted(per[key].items(), key=lambda kv: (-len(kv[1]["traces"]), -kv[1]["findings"], kv[0]))
        for rank, (h, e) in enumerate(ranked, 1):
            fn, loc = names.get(h, ("", ""))
            site_rows.append({"subject": subject, "config": config, "version": version, "site": h or "(none)",
                              "function": fn, "location": loc, "traces": len(e["traces"]), "of": n,
                              "findings": e["findings"], "named": e["named"],
                              "classes": ";".join("%s=%d" % kv for kv in sorted(e["classes"].items())),
                              "bug_class": any(of_class(subject, *ck.split("/", 1)) for ck in e["classes"]),
                              "at_bug_site": at_bug(subject, version, h), "rank": rank,
                              "reported_by_T": len(e["traces"]) >= k,
                              "reported_by_T_err": len(e["err_traces"]) >= k, "commit": commit})
        rep = [(h, e) for h, e in ranked if len(e["traces"]) >= k]
        pos = next((i for i, (h, e) in enumerate(rep, 1) if at_bug(subject, version, h)), "")
        rep_err = [(h, e) for h, e in sorted(per[key].items(), key=lambda kv: (-len(kv[1]["err_traces"]), kv[0]))
                   if len(e["err_traces"]) >= k]
        pos_err = next((i for i, (h, e) in enumerate(rep_err, 1) if at_bug(subject, version, h)), "")
        med, nrep = replay_seconds(a.replays_dir, subject, config)
        # replaying every alternative at the reported sites of one trace instead of one per site
        per_trace = sum(e["findings"] for h, e in rep) / n
        at = [e for h, e in rep if at_bug(subject, version, h)]
        tri_rows.append({"subject": subject, "label": label.get(subject, subject), "config": config,
                         "table": tables.get((subject, config), ""), "version": version, "traces": n, "k": k,
                         "predicted_sites": len(ranked), "reported_sites": len(rep),
                         "bug_site_reported": pos != "", "bug_site_rank": pos,
                         "bug_class_reported_sites": sum(1 for h, e in rep
                                                         if any(of_class(subject, *ck.split("/", 1)) for ck in e["classes"])),
                         "replays": len(rep),
                         "replay_s_median": "" if med is None else round(med, 1), "replay_rows": nrep,
                         "replay_s_total": "" if med is None else round(med * len(rep), 1),
                         "alternatives_per_trace": round(per_trace, 1),
                         "replay_s_all": "" if med is None else round(med * per_trace, 1),
                         "bug_share_at_site": "%d/%d" % (sum(e["named"] for e in at), sum(e["findings"] for e in at))
                         if at and version == "bug" else "",
                         "reported_sites_err": len(rep_err), "bug_site_reported_err": pos_err != "",
                         "bug_site_rank_err": pos_err, "commit": commit})
    # configurations whose traces have no predicted finding at all
    for key in sorted(ntr, key=lambda k: (order.get(k[0], 99), k[1], k[2])):
        if key not in per:
            subject, config, version = key
            tri_rows.append({"subject": subject, "label": label.get(subject, subject), "config": config,
                             "table": tables.get((subject, config), ""), "version": version, "traces": ntr[key],
                             "k": math.ceil(ntr[key] / 2), "predicted_sites": 0, "reported_sites": 0,
                             "bug_site_reported": False, "bug_site_rank": "", "bug_class_reported_sites": 0,
                             "replays": 0, "replay_s_median": "", "replay_rows": 0, "replay_s_total": "",
                             "alternatives_per_trace": 0, "replay_s_all": "", "bug_share_at_site": "",
                             "reported_sites_err": 0, "bug_site_reported_err": False, "bug_site_rank_err": "",
                             "commit": commit})
    tri_rows.sort(key=lambda r: (order.get(r["subject"], 99), r["config"], r["version"]))
    _write(os.path.join(a.outdir, "sites.csv"), site_rows)
    _write(os.path.join(a.outdir, "triage.csv"), tri_rows)

    # -------- the fixes' findings of the bug's class (tab:cost's caption), broken down
    fx = []
    for (subject, config, version), n in sorted(ntr.items(), key=lambda kv: (order.get(kv[0][0], 99), kv[0][1])):
        if version != "fix":
            continue
        mine = [r for r in tr_rows if (r["subject"], r["config"], r["version"]) == (subject, config, "fix")]
        cls_tr = [r for r in mine if r["bug_class"]]
        fx.append({"subject": subject, "label": label.get(subject, subject), "config": config,
                   "table": tables.get((subject, config), ""), "traces": n,
                   "with_bug_class": len(cls_tr),
                   "bug_class_median": statistics.median([r["bug_class"] for r in cls_tr]) if cls_tr else 0,
                   "bug_class_sites_median": statistics.median([r["bug_class_sites"] for r in cls_tr]) if cls_tr else 0,
                   "at_bug_function": sum(1 for r in cls_tr if r["bug_class_at_bug_site"]),
                   "elsewhere_only": sum(1 for r in cls_tr if not r["bug_class_at_bug_site"]),
                   "also_elsewhere": sum(1 for r in cls_tr if r["bug_class_elsewhere"]),
                   "named": sum(int(r["named"] or 0) for r in mine), "commit": commit})
    _write(os.path.join(a.outdir, "fixclass.csv"), fx)

    # -------- the findings that name the bug, by class and level, and where they are
    nm = collections.defaultdict(lambda: dict(findings=0, traces=set(), sites=set()))
    for x in rows:
        if x["version"] != "bug":
            continue
        for c, lv, h, th, n, k in x.get("groups") or []:
            if k:
                e = nm[(x["subject"], x["config"], c, lv)]
                e["findings"] += k
                e["traces"].add(x["archive"])
                e["sites"].add("%s (%s)" % (names.get(h, ("", ""))[0] or h.rsplit("/", 1)[-1], names.get(h, ("", ""))[1])
                               if h else "(none)")
    _write(os.path.join(a.outdir, "named.csv"), [
        {"subject": s_, "config": cfg, "table": tables.get((s_, cfg), ""), "class": c, "level": lv,
         "findings": e["findings"], "traces": len(e["traces"]), "of": ntr[(s_, cfg, "bug")],
         "sites": " | ".join(sorted(e["sites"])), "commit": commit}
        for (s_, cfg, c, lv), e in sorted(nm.items(), key=lambda kv: (order.get(kv[0][0], 99), kv[0][1:]))])
    for r in tri_rows:
        print("%-11s %-16s %-4s n=%-3s sites %4s reported %3s bug site %s (rank %s) replays %s, %s s" % (
            r["subject"], r["config"], r["version"], r["traces"], r["predicted_sites"], r["reported_sites"],
            r["bug_site_reported"], r["bug_site_rank"], r["replays"], r["replay_s_total"]))
    return 0


# ------------------------------------------------------------------ the thread bugs

THREAD_LABEL = {"slate": "SLATE CALU", "dlaf": "DLA-Future copy", "parsec": "PaRSEC reshape"}
# the committed scripts' control cells, where the bug cannot strike (tables.py, _camp_threads)
THREAD_CONTROLS = {("slate", "square-2x2"), ("slate", "wide-2x2-1thread"), ("slate", "mt9-2x2"),
                   ("slate", "partial-2x2"), ("dlaf", "2x2-offset-jitter"), ("dlaf", "2x1-offset-1thread"),
                   ("parsec", "vp1-mt"), ("parsec", "vp2-serialized")}
RECEIVE = tuple("1" + c for c in "abcdef")


def threads(a) -> int:
    """The thread campaigns' traced runs (results/<app>/traced-openmpi.csv): their analyses' reports
    as the campaign kept them (state/threads/<app>/traced-openmpi-<run>/work/<cell>-<variant>-1/
    report.json, which names each finding's site), in the tables of `summary`. The bug's site is
    the site of a receive alternative (1a to 1f) in a cell where the bug can strike: the
    campaign's tables count those findings (SLATE's in permuteRows, DLA-Future's and PaRSEC's at
    the colliding tags), and no fixed or control cell has one."""
    import provenance
    commit = a.commit or provenance.code_commit()
    tr_rows, per, ntr = [], collections.defaultdict(lambda: collections.defaultdict(
        lambda: dict(traces=set(), err_traces=set(), findings=0, classes=collections.Counter()))), collections.Counter()
    loaded = []
    for app in ("slate", "dlaf", "parsec"):
        for path in sorted(glob.glob(os.path.join(a.reports, app, "traced-openmpi-*", "work", "*", "report.json"))):
            run = int(path.split("traced-openmpi-")[1].split("/")[0])
            cell, variant = os.path.basename(os.path.dirname(path)).rsplit("-", 1)[0].rsplit("-", 1)
            with open(path) as fh:
                rep = json.load(fh)
            loaded.append((app, cell, variant, run, rep))
    bug_sites = collections.defaultdict(set)
    for app, cell, variant, run, rep in loaded:
        if variant == "plain" and (app, cell) not in THREAD_CONTROLS:
            for f in rep["findings"]:
                if f["cls"] in RECEIVE and f["level"] == "L1" and f.get("site"):
                    bug_sites[app].add(f["site"])
    for app, cell, variant, run, rep in sorted(loaded, key=lambda x: x[:4]):
        fs = rep["findings"]
        lev = collections.Counter(f["level"] for f in fs)
        by = collections.Counter("%s/%s" % (f["cls"], f["level"]) for f in fs)
        sites_all = {f.get("site") or "" for f in fs} - {""}
        pred = [f for f in fs if f["level"] in PREDICTED]
        key = (app, cell, variant)
        ntr[key] += 1
        for f in pred:
            e = per[key][f.get("site") or ""]
            e["traces"].add(run)
            if f["cls"] in ERROR_CLASSES:
                e["err_traces"].add(run)
            e["findings"] += 1
            e["classes"]["%s/%s" % (f["cls"], f["level"])] += 1
        tr_rows.append({
            "subject": app, "config": cell, "control": (app, cell) in THREAD_CONTROLS, "version": variant, "run": run,
            "status": rep.get("status", ""), "findings": len(fs), "L1": lev["L1"], "L1+SP": lev["L1+SP"],
            "L1+L": lev["L1+L"], "L2": lev["L2"], "observed": lev["observed"],
            "by_class": ";".join("%s=%d" % kv for kv in sorted(by.items())),
            "receive_alternatives": sum(1 for f in fs if f["cls"] in RECEIVE and f["level"] == "L1"),
            "error_class": sum(1 for f in fs if f["cls"] in ERROR_CLASSES),
            "sites": len(sites_all), "predicted_sites": len({f.get("site") or "" for f in pred} - {""}),
            "without_site": sum(1 for f in fs if not f.get("site")),
            "bug_site_reported": bool(sites_all & bug_sites[app]),
            "analysis_commit": rep.get("analysis_commit", ""), "commit": commit})
    _write(os.path.join(a.outdir, "threads-traces.csv"), tr_rows)
    site_rows, tri_rows = [], []
    for key in sorted(ntr):
        app, cell, variant = key
        n, k = ntr[key], math.ceil(ntr[key] / 2)
        ranked = sorted(per[key].items(), key=lambda kv: (-len(kv[1]["traces"]), -kv[1]["findings"], kv[0]))
        for rank, (h, e) in enumerate(ranked, 1):
            site_rows.append({"subject": app, "config": cell, "control": (app, cell) in THREAD_CONTROLS,
                              "version": variant, "site": h or "(none)", "traces": len(e["traces"]), "of": n,
                              "findings": e["findings"],
                              "classes": ";".join("%s=%d" % kv for kv in sorted(e["classes"].items())),
                              "at_bug_site": h in bug_sites[app], "rank": rank, "reported_by_T": len(e["traces"]) >= k,
                              "commit": commit})
        rep_ = [(h, e) for h, e in ranked if len(e["traces"]) >= k]
        pos = next((i for i, (h, e) in enumerate(rep_, 1) if h in bug_sites[app]), "")
        rep_err = [(h, e) for h, e in ranked if len(e["err_traces"]) >= k]
        tri_rows.append({"subject": app, "label": THREAD_LABEL[app], "config": cell,
                         "control": (app, cell) in THREAD_CONTROLS, "version": variant, "traces": n, "k": k,
                         "predicted_sites": len(ranked), "reported_sites": len(rep_),
                         "reported_without_site": sum(1 for h, e in rep_ if not h),
                         "bug_site_reported": pos != "", "bug_site_rank": pos,
                         "reported_sites_err": len(rep_err),
                         "bug_site_reported_err": any(h in bug_sites[app] for h, e in rep_err), "commit": commit})
    _write(os.path.join(a.outdir, "threads-sites.csv"), site_rows)
    _write(os.path.join(a.outdir, "threads-triage.csv"), tri_rows)
    for r in tri_rows:
        print("%-7s %-20s %-6s n=%-3s sites %4s reported %3s (%s without a site) bug site %s" % (
            r["subject"], r["config"], r["version"], r["traces"], r["predicted_sites"], r["reported_sites"],
            r["reported_without_site"], r["bug_site_reported"]))
    return 0


def _write(path, rows):
    if not rows:
        return
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--traces", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--jobs", type=int, required=True)
    r.add_argument("--timeout", type=int, default=7200)
    r.add_argument("--subjects", default=".")
    r.add_argument("--configs", default=".")
    r.add_argument("--versions", default="bug,fix")
    o = sub.add_parser("one")
    o.add_argument("--subject", required=True)
    o.add_argument("--version", required=True)
    o.add_argument("--archive", required=True)
    y = sub.add_parser("symbolize")
    y.add_argument("inputs", nargs="+")
    y.add_argument("--map", action="append", default=[], help="PREFIX=DIR: an object path's PREFIX is DIR here")
    y.add_argument("--out", required=True)
    s = sub.add_parser("summary")
    s.add_argument("inputs", nargs="+")
    s.add_argument("--sites", required=True)
    s.add_argument("--replays-dir", default=RESULTS)
    s.add_argument("--outdir", required=True)
    s.add_argument("--commit", default="")
    t = sub.add_parser("threads")
    t.add_argument("--reports", required=True, help="the thread campaigns' state/threads directory (or a copy of its reports)")
    t.add_argument("--outdir", required=True)
    t.add_argument("--commit", default="")
    a = p.parse_args(argv)
    return {"run": run, "one": one, "symbolize": symbolize, "summary": summary, "threads": threads}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
