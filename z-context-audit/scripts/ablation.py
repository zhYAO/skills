#!/usr/bin/env python3
"""Freeze a private A/B/C run schedule and score complete, audited blind trials."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
from statistics import median
import subprocess

ARMS = "ABC"
RULE = "mean of per-task medians, larger must beat every smaller by threshold, v1"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def read(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)


def git(repo, *args):
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(repo), *args])


def check_snapshots(repo, plan):
    commits = plan["commits"]
    require(isinstance(commits, dict) and set(commits) == set(ARMS), "need commits A, B and C")
    for arm, ref in commits.items():
        require(nonempty(ref), "missing commit")
        commits[arm] = git(repo, "rev-parse", "--verify", "--end-of-options",
                           ref + "^{commit}").decode().strip()
    paths = plan["text_paths"]
    require(isinstance(paths, list) and all(nonempty(p) for p in paths)
            and len(set(paths)) == len(paths), "need unique text_paths")
    # Only regular UTF-8 blobs may be added, removed or changed. Git paths are literal.
    changed = set()
    for arm in "BC":
        fields = git(repo, "diff-tree", "-r", "--no-commit-id", "--raw", "-z", "--no-abbrev",
                     "--no-renames", "--ignore-submodules=none", "--no-ext-diff",
                     commits["A"], commits[arm], "--").split(b"\0")
        for meta, name in zip(fields[::2], fields[1::2]):
            path = os.fsdecode(name)
            require(path in paths, f"unregistered difference at {path!r}")
            changed.add(path)
            before, after, old, new, status = meta[1:].split()
            require({before, after} <= {b"100644", b"000000"} and status in (b"M", b"A", b"D"),
                    f"unexpected mode or object at {path!r}")
            for mode, oid in ((before, old), (after, new)):
                if mode == b"100644":
                    blob = git(repo, "cat-file", "blob", oid.decode())
                    require(b"\0" not in blob, f"binary difference at {path!r}")
                    blob.decode("utf-8")
    require(changed == set(paths), "text_paths must equal the union of all changed paths")


def register(args):
    plan = read(args.plan.read_bytes())
    tasks = plan["tasks"]
    require(isinstance(tasks, dict) and 1 <= len(tasks) <= 2, "need one or two tasks")
    for t, spec in tasks.items():
        require(nonempty(t) and all(nonempty(spec[k]) for k in ("prompt", "stress", "rubric")),
                "each task needs a prompt, stress case and rubric")
        require(type(spec["probe_max"]) is int and 0 < spec["probe_max"] < 100,
                "probe_max must be an integer from 1 to 99")
    require(all(nonempty(plan[k]) for k in ("controls", "judge", "invalid_policy")),
            "missing controls, judge or invalid_policy")
    threshold = plan.setdefault("threshold", 2)
    require(type(threshold) is int and 1 <= threshold <= 100, "invalid threshold")
    check_snapshots(args.repo, plan)
    trials = [dict(id=secrets.token_hex(12), task=t, arm=a, repeat=i)
              for t in tasks for a in ARMS for i in range(1, 4)]
    secrets.SystemRandom().shuffle(trials)
    private = dict(registered=datetime.now(timezone.utc).isoformat(), rule=RULE,
                   plan=plan, trials=trials)
    raw = (json.dumps(private, ensure_ascii=False, indent=2) + "\n").encode()
    with open(args.lock, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as out:
        out.write(raw)
    print(hashlib.sha256(raw).hexdigest())


def index_records(file, expected):
    rows = read(file.read_bytes())
    require(isinstance(rows, list), "expected an array of records")
    by_id = {r["id"]: r for r in rows}
    require(len(rows) == len(by_id) and set(by_id) == expected,
            f"{file.name}: missing, duplicate or unknown trial IDs")
    return by_id


def verify_traces(audit, directory):
    root = directory.resolve()
    hashes = {}
    for key, row in audit.items():
        require(row["clean"] is True and nonempty(row["trace"]), f"{key}: incomplete audit")
        relative = Path(row["trace"])
        require(not relative.is_absolute(), f"{key}: trace must use a relative path")
        trace = (root / relative).resolve(strict=True)
        require(root in trace.parents and trace.is_file(), f"{key}: invalid trace location")
        digest = hashlib.sha256()
        has_data = False
        with trace.open("rb") as src:
            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                has_data = has_data or bool(chunk.strip())
                digest.update(chunk)
        require(has_data, f"{key}: empty trace")
        require(digest.hexdigest() not in hashes.values(), f"{key}: duplicate trace content")
        hashes[key] = digest.hexdigest()
    return hashes


def score(args):
    raw = args.lock.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == args.sha256, "registration hash mismatch")
    lock = read(raw)
    require(lock["rule"] == RULE, "scoring rule version mismatch")
    plan, trials = lock["plan"], lock["trials"]
    tasks = plan["tasks"]
    ids = {r["id"] for r in trials}
    slots = {(r["task"], r["arm"], r["repeat"]) for r in trials}
    require(len(ids) == len(trials) == 9 * len(tasks) and
            slots == {(t, a, i) for t in tasks for a in ARMS for i in (1, 2, 3)}, "invalid schedule")
    audit = index_records(args.audit, ids)
    trace_hashes = verify_traces(audit, args.audit.parent)
    marks = index_records(args.scores, ids)
    card = {t: {a: [] for a in ARMS} for t in tasks}
    for row in trials:
        t, a = row["task"], row["arm"]
        m = marks[row["id"]]
        cap = tasks[t]["probe_max"]
        require(set(m) == {"id", "probe", "judge"}, "scores must contain only id, probe, judge")
        for key, limit in (("probe", cap), ("judge", 100 - cap)):
            require(type(m[key]) is int and 0 <= m[key] <= limit, f"invalid {key} score")
        card[t][a].append(dict(id=row["id"], repeat=row["repeat"], probe=m["probe"],
                               judge=m["judge"], total=m["probe"] + m["judge"]))
    med = {t: {a: median(m["total"] for m in groups[a]) for a in ARMS}
           for t, groups in card.items()}
    means = {a: sum(m[a] for m in med.values()) / len(tasks) for a in ARMS}
    gaps = {"B-C": means["B"] - means["C"], "A-B": means["A"] - means["B"],
            "A-C": means["A"] - means["C"]}
    threshold = plan["threshold"]
    keep = "C"
    if gaps["B-C"] >= threshold:
        keep = "B"
    if min(gaps["A-B"], gaps["A-C"]) >= threshold:
        keep = "A"
    print(json.dumps(dict(registration=args.sha256, trace_sha256=trace_hashes,
                          scores=card, medians=med, means=means,
                          deltas=gaps, threshold=threshold, selected=keep),
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    reg = commands.add_parser("register", help="validate Git differences and create private lock")
    for name in ("repo", "plan", "lock"):
        reg.add_argument(name, type=Path)
    calc = commands.add_parser("score", help="unblind only after independent scores are sealed")
    calc.add_argument("lock", type=Path)
    calc.add_argument("sha256")
    calc.add_argument("scores", type=Path)
    calc.add_argument("audit", type=Path)
    opts = cli.parse_args()
    try:
        (register if opts.command == "register" else score)(opts)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        cli.error(str(exc))
