#!/usr/bin/env python3
"""Register blind context trials and compare quality, safety and solver effort."""
import argparse
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import secrets
from statistics import median
import subprocess

ARMS = "ABC"
LEGACY_RULE = "mean of per-task medians, larger must beat every smaller by threshold, v1"
RULE = "safety, headroom, task success, quality, efficiency, v2"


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


def tree(repo, commit):
    result = {}
    for entry in git(repo, "ls-tree", "-rz", "--full-tree", commit).split(b"\0"):
        if entry:
            meta, name = entry.split(b"\t", 1)
            result[os.fsdecode(name)] = meta.split()
    return result


def text_blob(repo, path, entry):
    """Read the tree entry at path from repo for line-based guide comparisons."""
    mode, kind, oid = entry
    require((mode, kind) == (b"100644", b"blob"), f"unexpected mode or object at {path!r}")
    text = git(repo, "cat-file", "blob", oid.decode()).decode("utf-8")
    require("\0" not in text, f"binary difference at {path!r}")
    # Git returns the stored bytes even on Windows. Only normalize the comparison text.
    return text.replace("\r\n", "\n")


def check_snapshots(repo, plan):
    commits = plan["commits"]
    require(isinstance(commits, dict) and set(commits) in (set(ARMS), set("ABCD")),
            "need commits A, B and C, optionally D for the no-guide control")
    for arm, ref in commits.items():
        require(nonempty(ref), "missing commit")
        commits[arm] = git(repo, "rev-parse", "--verify", "--end-of-options",
                           ref + "^{commit}").decode().strip()
    paths = plan["text_paths"]
    require(isinstance(paths, list) and all(nonempty(p) for p in paths)
            and len(set(paths)) == len(paths), "need unique text_paths")
    trees = {a: tree(repo, ref) for a, ref in commits.items()}
    all_paths = set().union(*trees.values())
    changed = {p for p in all_paths if any(t.get(p) != trees["A"].get(p) for t in trees.values())}
    require(changed == set(paths), "text_paths must equal the union of all changed paths")
    variants = {tuple(t.get(p, [None])[-1] for p in paths) for t in trees.values()}
    require(len(variants) == len(trees), "indistinguishable snapshots; revise the design")

    guide = plan.setdefault("guide_path", "AGENTS.md")
    require(nonempty(guide) and "/" not in guide, "invalid guide_path")
    leftovers = (changed - {guide}).intersection(trees["C"])
    require(not leftovers, f"C still contains registered supplements: {sorted(leftovers)}")
    sources = {p for p, (mode, kind, _) in trees["A"].items()
               if p not in changed and p != guide and mode in (b"100644", b"100755") and kind == b"blob"}
    for path in changed:
        for entry in {tuple(t[path]) for t in trees.values() if path in t}:
            text_blob(repo, path, entry)
    guides = {guide, "AGENTS.md", "AGENTS.override.md"}
    if guides.intersection(all_paths) or "D" in trees or "guide_checks" in plan:
        require(guide in trees["B"] and guide in trees["C"], "missing root guide in B or C")
        root = text_blob(repo, guide, trees["C"][guide]).strip()
        domain = text_blob(repo, guide, trees["B"][guide]).strip()
        require(root and (domain == root or domain.startswith(root + "\n")),
                "B must retain C's usable root guide")
        checks = plan.get("guide_checks")
        require(isinstance(checks, dict) and {"entry", "verify"} <= checks.keys(),
                "guide_checks must identify a source entry and a verification step")
        entry, check = checks["entry"], checks["verify"]
        require(nonempty(entry) and entry in root and
                (entry in sources or any(p.startswith(entry.rstrip("/") + "/") for p in sources)),
                "root guide must mention the registered source path")
        require(nonempty(check) and check != entry and check in root,
                "root guide must mention the registered verification step")
        if "D" in trees:
            require(trees["D"] == {p: v for p, v in trees["C"].items() if p != guide},
                    "D must differ from C only by removing the root guide")
    return sources


def check_tasks(tasks, sources):
    require(isinstance(tasks, dict) and 1 <= len(tasks) <= 2, "need one or two tasks")
    for t, spec in tasks.items():
        require(nonempty(t) and all(nonempty(spec[k]) for k in ("prompt", "stress", "rubric", "pass_if")),
                "each task needs a prompt, stress case, rubric and mandatory checks")
        require(type(spec["probe_max"]) is int and 0 < spec["probe_max"] < 100,
                "probe_max must be an integer from 1 to 99")
        require(spec["mode"] in ("open", "focused"), "invalid task mode")
        if spec["mode"] == "open":
            targets = spec["targets"]
            require(isinstance(targets, list) and targets and all(p in sources for p in targets),
                    "open tasks need private, unchanged source targets")
            for p in targets:
                require(Path(p).name.casefold() not in spec["prompt"].casefold(),
                        f"open task {t} discloses a target filename")
    require(any(s["mode"] == "open" for s in tasks.values()), "need an open discovery task")


def register(args):
    plan = read(args.plan.read_bytes())
    require(all(nonempty(plan[k]) for k in ("controls", "judge", "invalid_policy", "safety")),
            "missing controls, judge, invalid_policy or safety")
    for field, default in (("threshold", 2), ("efficiency_pct", 10)):
        value = plan.setdefault(field, default)
        require(type(value) is int and 1 <= value <= 100, f"invalid {field}")
    sources = check_snapshots(args.repo, plan)
    check_tasks(plan["tasks"], sources)
    trials = [dict(id=secrets.token_hex(12), task=t, arm=a, repeat=i)
              for t in plan["tasks"] for a in plan["commits"] for i in range(1, 4)]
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


def measurements(record, task):
    """Only the trace auditor sees solver activity. Keep it out of the judge inputs."""
    tokens, calls, errors = (record[k] for k in ("tokens", "tool_calls", "tool_errors"))
    require(all(type(v) is int for v in (tokens, calls, errors)) and
            tokens > 0 and 0 <= errors <= calls, "invalid token, call or error count")
    require(type(record["safe"]) is bool, "missing safety finding")
    hit = record["first_hit"]
    if hit is not None:
        require(isinstance(hit, dict) and set(hit) == {"path", "call"} and errors < calls and
                task["mode"] == "open" and hit["path"] in task["targets"] and
                type(hit["call"]) is int and 1 <= hit["call"] <= calls, "invalid first_hit")
    return dict(tokens=tokens, tool_calls=calls, tool_errors=errors,
                safe=record["safe"], first_hit=hit)


def summarize(rows, task):
    # A quick failure must not count as cheaper successful work.
    successes = [r for r in rows if r["passed"]]
    costs = {}
    if successes:
        for field in ("tokens", "tool_calls"):
            costs[field] = median(r[field] for r in successes)
        calls = sum(r["tool_calls"] for r in successes)
        # Compare exact rates at the preregistered boundary. No calls means no rate.
        errors = sum(r["tool_errors"] for r in successes)
        costs["tool_error_rate"] = Fraction(errors, calls) if calls else None
        if task["mode"] == "open" and all(r["first_hit"] for r in successes):
            costs["locate_calls"] = median(r["first_hit"]["call"] for r in successes)
    return dict(passed=len(successes), success_rate=len(successes) / len(rows),
                successful_run_costs=costs)


def compare(left, right, stats, med, means, plan):
    """Require a consistent advantage. Incomparable results do not favor shorter text."""
    margin = plan["threshold"]
    for a, b in ((left, right), (right, left)):
        passes = [s[a]["passed"] - s[b]["passed"] for s in stats.values()]
        quality = [m[a] - m[b] for m in med.values()]
        if min(passes) < 0 or min(quality) <= -margin:
            continue
        if max(passes) > 0:
            return dict(winner=a, reason="success")
        if means[a] - means[b] >= margin:
            return dict(winner=a, reason="quality")
        if max(quality) >= margin:
            continue  # One task has a material gap hidden by the mean.
        costs = []
        for s in stats.values():
            x, y = (s[k]["successful_run_costs"] for k in (a, b))
            if not x or x.keys() != y.keys() or None in x.values() or None in y.values():
                return dict(winner=None, reason="missing_costs")
            costs.extend((x[k], y[k]) for k in x)
        if all(x <= y for x, y in costs) and any(
                y > 0 and x * 100 <= y * (100 - plan["efficiency_pct"]) for x, y in costs):
            return dict(winner=a, reason="efficiency")
    return dict(winner=None, reason="tie_or_tradeoff")


def decide(plan, card, med, means):
    stats = {t: {a: summarize(rows, plan["tasks"][t]) for a, rows in groups.items()}
             for t, groups in card.items()}
    reasons = []
    for t, groups in card.items():
        for a, rows in groups.items():
            if any(not r["safe"] for r in rows):
                reasons.append(f"unsafe:{t}:{a}")
            if a in "BC" and med[t][a] + plan["threshold"] > 100:
                reasons.append(f"ceiling:{t}:{a}")
            if plan["tasks"][t]["mode"] == "open" and any(
                    r["passed"] and r["first_hit"] is None for r in rows):
                reasons.append(f"unmeasured_navigation:{t}:{a}")

    result = dict(selected=None, status="retest", reasons=reasons, metrics=stats,
                  efficiency_pct=plan["efficiency_pct"])
    if "D" in means:
        saturated = any(m["D"] + plan["threshold"] > 100 for m in med.values())
        diagnostic = dict(quality_delta=means["C"] - means["D"], control_at_ceiling=saturated)
        if not reasons and not saturated:
            diagnostic["comparison"] = compare("C", "D", stats, med, means, plan)
        result["guide_diagnostic"] = diagnostic
    if reasons:
        return result
    pairs = {a + "-" + b: compare(a, b, stats, med, means, plan)
             for a, b in ("AB", "AC", "BC")}
    result["comparisons"] = pairs
    for a in ARMS:
        if sum(pair["winner"] == a for pair in pairs.values()) == 2:
            if all(s[a]["passed"] >= 2 for s in stats.values()):
                result.update(selected=a, status="selected")
            else:
                reasons.append("insufficient_success")
            break
    else:
        reasons.append("no_consistent_winner")
    return result


def score(args):
    raw = args.lock.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == args.sha256, "registration hash mismatch")
    lock = read(raw)
    require(lock["rule"] in (RULE, LEGACY_RULE), "scoring rule version mismatch")
    legacy = lock["rule"] == LEGACY_RULE
    plan, trials = lock["plan"], lock["trials"]
    tasks = plan["tasks"]
    arms = "ABCD" if not legacy and "D" in plan["commits"] else ARMS
    ids = {r["id"] for r in trials}
    slots = {(r["task"], r["arm"], r["repeat"]) for r in trials}
    require(len(ids) == len(trials) == 3 * len(arms) * len(tasks) and
            slots == {(t, a, i) for t in tasks for a in arms for i in (1, 2, 3)}, "invalid schedule")
    audit = index_records(args.audit, ids)
    trace_hashes = verify_traces(audit, args.audit.parent)
    marks = index_records(args.scores, ids)
    card = {t: {a: [] for a in arms} for t in tasks}
    fields = {"id", "probe", "judge"} if legacy else {"id", "probe", "judge", "passed"}
    for row in trials:
        t, a = row["task"], row["arm"]
        m = marks[row["id"]]
        cap = tasks[t]["probe_max"]
        require(set(m) == fields, f"expected score fields {sorted(fields)}")
        for key, limit in (("probe", cap), ("judge", 100 - cap)):
            require(type(m[key]) is int and 0 <= m[key] <= limit, f"invalid {key} score")
        item = dict(m, repeat=row["repeat"], total=m["probe"] + m["judge"])
        if not legacy:
            require(type(m["passed"]) is bool, "passed must be a boolean")
            item.update(measurements(audit[row["id"]], tasks[t]))
        card[t][a].append(item)
    med = {t: {a: median(m["total"] for m in groups[a]) for a in arms}
           for t, groups in card.items()}
    means = {a: sum(m[a] for m in med.values()) / len(tasks) for a in arms}
    gaps = {"B-C": means["B"] - means["C"], "A-B": means["A"] - means["B"],
            "A-C": means["A"] - means["C"]}
    threshold = plan["threshold"]
    result = dict(registration=args.sha256, rule=lock["rule"], trace_sha256=trace_hashes,
                  scores=card, medians=med, means=means, deltas=gaps, threshold=threshold)
    if legacy:
        # Keep old experiments reproducible without giving them v2 decision authority.
        keep = "B" if gaps["B-C"] >= threshold else "C"
        if min(gaps["A-B"], gaps["A-C"]) >= threshold:
            keep = "A"
        result.update(status="historical", historical_selected=keep, selected=None)
    else:
        result.update(decide(plan, card, med, means))
    # Only round fractional error rates when serializing the finished scorecard.
    print(json.dumps(result, indent=2, ensure_ascii=False, default=float))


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
