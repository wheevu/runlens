"""Eval-hygiene audit: duplicates, train/eval leakage, licensing, flakes."""

import hashlib
import re
from dataclasses import asdict

from .schema import DOMAINS, SPLITS, TASK_SCHEMA

_REQUIRED = ["schema", "task_id", "split", "domain", "title", "prompt", "license"]


def normalize_text(text):
    """Lowercase, strip punctuation (keep word chars/underscore), collapse ws."""
    cleaned = re.sub(r"[^\w\s]", " ", str(text or "").lower())
    return " ".join(cleaned.split())


def shingles(text):
    """5-word shingles; 3-word fallback when fewer than 8 tokens."""
    tokens = normalize_text(text).split()
    if not tokens:
        return set()
    if len(tokens) < 3:
        return {" ".join(tokens)}
    n = 5 if len(tokens) >= 8 else 3
    return {" ".join(tokens[i:i + n]) for i in range(len(tokens) - n + 1)}


def jaccard(a, b):
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def prompt_hash(text):
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def _as_dict(item):
    if isinstance(item, dict):
        return item
    if hasattr(item, "__dataclass_fields__"):
        return asdict(item)
    return dict(vars(item))


def _prompt(d):
    return d.get("prompt") or ""


def _schema_issues(eval_dicts):
    issues = []
    for d in eval_dicts:
        tid = str(d.get("task_id") or "")
        for f in _REQUIRED:
            if f == "license":
                continue  # license handled as warning below
            if f not in d or d.get(f) is None or (isinstance(d.get(f), str) and not d[f].strip()):
                issues.append({"task_id": tid, "issue": f"missing or empty required field '{f}'",
                               "severity": "blocker"})
        if d.get("schema") and d["schema"] != TASK_SCHEMA:
            issues.append({"task_id": tid, "issue": f"invalid schema {d['schema']!r}",
                           "severity": "blocker"})
        if d.get("split") and d["split"] not in SPLITS:
            issues.append({"task_id": tid, "issue": f"invalid split {d['split']!r}",
                           "severity": "blocker"})
        if d.get("domain") and d["domain"] not in DOMAINS:
            issues.append({"task_id": tid, "issue": f"invalid domain {d['domain']!r}",
                           "severity": "blocker"})
        lic = d.get("license")
        if lic is None or (isinstance(lic, str) and (not lic.strip() or lic.strip() == "missing")):
            issues.append({"task_id": tid, "issue": "missing license", "severity": "warning"})
    return issues


def _flatten_runs(runs):
    flat = []
    for item in runs or []:
        if isinstance(item, (list, tuple)):
            flat.extend(item)
        else:
            flat.append(item)
    return [_as_dict(r) for r in flat]


def audit_hygiene(eval_tasks, train_tasks=None, runs=None,
                  near_dup_threshold=0.75, leak_threshold=0.70):
    """Audit eval tasks (Task objects or raw dicts) -> hygiene receipt.

    Raw dicts are accepted so missing-field findings are reported here
    instead of raising at load time. Seed flakiness: a task_id seen with
    both pass and fail across runs; flaky_rate = minority-outcome share
    of determinate (pass/fail) observations.
    """
    evals = [_as_dict(t) for t in (eval_tasks or [])]
    trains = [_as_dict(t) for t in (train_tasks or [])]
    hashes = [prompt_hash(_prompt(d)) if _prompt(d).strip() else "" for d in evals]
    eval_shingles = [shingles(_prompt(d)) for d in evals]

    exact = []
    groups = {}
    for d, h in zip(evals, hashes):
        if h:
            groups.setdefault(h, []).append(str(d.get("task_id") or ""))
    for h, ids in sorted(groups.items()):
        if len(ids) > 1:
            exact.append({"task_ids": sorted(ids), "hash": h})
    exact_pairs = {tuple(sorted(e["task_ids"])) for e in exact}

    near, near_blockers = [], 0
    for i in range(len(evals)):
        for j in range(i + 1, len(evals)):
            if not hashes[i] or not hashes[j] or hashes[i] == hashes[j]:
                continue
            ids = sorted([str(evals[i].get("task_id") or ""), str(evals[j].get("task_id") or "")])
            if tuple(ids) in exact_pairs:
                continue
            score = jaccard(eval_shingles[i], eval_shingles[j])
            if score >= near_dup_threshold:
                near.append({"task_ids": ids, "score": score,
                             "hash_a": hashes[i], "hash_b": hashes[j]})
                if score >= 0.90:
                    near_blockers += 1
    near.sort(key=lambda e: (-e["score"], e["task_ids"]))

    leakage = []
    train_hashes = [prompt_hash(_prompt(d)) if _prompt(d).strip() else "" for d in trains]
    train_shingles = [shingles(_prompt(d)) for d in trains]
    for i, ev in enumerate(evals):
        if not hashes[i]:
            continue
        for k, tr in enumerate(trains):
            if not train_hashes[k]:
                continue
            if hashes[i] == train_hashes[k]:
                leakage.append({"eval_task_id": str(ev.get("task_id") or ""),
                                "train_task_id": str(tr.get("task_id") or ""),
                                "score": 1.0, "kind": "exact"})
                continue
            score = jaccard(eval_shingles[i], train_shingles[k])
            if score >= leak_threshold:
                leakage.append({"eval_task_id": str(ev.get("task_id") or ""),
                                "train_task_id": str(tr.get("task_id") or ""),
                                "score": score, "kind": "shingle"})
    leakage.sort(key=lambda e: (e["eval_task_id"], e["train_task_id"]))

    schema_issues = _schema_issues(evals)

    # Flakiness is per-config: outcomes differing across *different* configs
    # (e.g. baseline vs optimized harness) are config effects, not seed flakes.
    by_task = {}
    for r in _flatten_runs(runs):
        tid = r.get("task_id")
        if tid and r.get("status") in ("pass", "fail"):
            cfg = r.get("config") or {}
            sig = tuple(sorted((str(k), str(v)) for k, v in cfg.items()))
            by_task.setdefault((sig, str(tid)), []).append(r)
    flakes = []
    for (_sig, tid), recs in sorted(by_task.items(), key=lambda kv: kv[0][1]):
        npass = sum(1 for r in recs if r["status"] == "pass")
        nfail = len(recs) - npass
        if npass and nfail:
            seeds = sorted({r.get("seed") for r in recs if r.get("seed") is not None})
            flakes.append({"task_id": tid, "seeds": seeds,
                           "flaky_rate": min(npass, nfail) / len(recs)})

    blockers = (len(exact) + len(leakage) + near_blockers
                + sum(1 for s in schema_issues if s["severity"] == "blocker"))
    warnings = (len(near) - near_blockers + len(flakes)
                + sum(1 for s in schema_issues if s["severity"] == "warning"))
    checks = {
        "exact_duplicates": exact,
        "near_duplicates": near,
        "train_eval_leakage": leakage,
        "schema_and_licensing": schema_issues,
        "seed_flakiness": flakes,
    }
    return {
        "schema": "runlens.hygiene/v1",
        "counts": {
            "eval_tasks": len(evals),
            "train_tasks": len(trains),
            "issues_total": blockers + warnings,
            "blockers": blockers,
            "warnings": warnings,
        },
        "checks": checks,
        "verdict": "fail" if blockers else "pass",
    }
