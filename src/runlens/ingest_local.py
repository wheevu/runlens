"""Read-only offline ingestion of local OpenCode and T3 sessions for TTCO analysis.

Converts local harness databases (OpenCode ``session_v2`` and T3 ``statev2.sqlite``)
into:
1. Frozen ``runlens.run_record/v1`` JSONL records compatible with ``runlens compare``
   and ``runlens validate``.
2. A Time-to-Correct-Outcome (TTCO) baseline report that strictly separates real
   engineering work from evaluation/benchmark workspaces and synthetic smoke probes,
   includes failed/cancelled/abandoned runs, tracks pre-edit exploration turns,
   KV-cache hit rates, and flags 24-hour corrective rework on the same files.

All source databases are opened strictly read-only (``mode=ro``). No prompts or
private session text are emitted by default.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .compare import percentile
from .schema import RUN_SCHEMA, RunRecord, validate_run_dict

TTCO_REPORT_SCHEMA = "runlens.ttco_report/v1"

_EVAL_DIR_PATTERNS = (
    re.compile(r"/domain-coordination/workspaces/", re.I),
    re.compile(r"^/(?:private/)?(?:tmp|var/folders)/", re.I),
    re.compile(r"/worktrees/(?:agent-infra|autopilot)-", re.I),
)

_EVAL_TITLE_PATTERNS = (
    re.compile(r"^eval:", re.I),
    re.compile(r"^clean-lane:", re.I),
    re.compile(r"^race-(?:serial|parallel|sniper|native)", re.I),
    re.compile(r"^warm session ", re.I),
    re.compile(r"^(?:native|wave|vi\d|vii)\b.*(?:bench|race|rehearsal|canary|fixture|smoke)", re.I),
    re.compile(r"\b(?:classifyTestOutput|distinguishing input|counterexample fixture)\b", re.I),
)

_SMOKE_TITLE_PATTERNS = (
    re.compile(r"^(?:reply(?: only)? with(?: only)? ok|exact ok reply|ping|smoke|test)$", re.I),
)

_REWORK_TITLE_RE = re.compile(
    r"\b(?:fix|bug|revert|broken|regress|crash|fail|hotfix|repair|patch|typo|error|recover)\b",
    re.I,
)

_EXPLORE_TOOLS = {"read", "grep", "glob", "list", "probe", "batch", "search", "webfetch", "websearch"}
_EDIT_TOOLS = {"edit", "write", "patch", "multi_edit"}


def classify_cohort(directory: str | None, title: str | None, tool_calls: int = 0) -> str:
    """Separate real engineering work from eval workspaces and synthetic smoke pings."""
    t = (title or "").strip()
    d = (directory or "").strip()
    if any(p.search(t) for p in _SMOKE_TITLE_PATTERNS):
        return "smoke"
    if any(p.search(d) for p in _EVAL_DIR_PATTERNS):
        return "eval"
    if any(p.search(t) for p in _EVAL_TITLE_PATTERNS):
        return "eval"
    if tool_calls == 0 and len(t) <= 24 and re.fullmatch(r"(?:ok|hi|hello|test|ping)[.!?\s]*", t, re.I):
        return "smoke"
    return "real"


def _parse_iso_ms(raw: str | None) -> float | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.timestamp() * 1000.0
    except ValueError:
        return None


def _parse_model_label(raw: str | None) -> str:
    if not raw:
        return "unknown"
    s = raw.strip()
    if s.startswith("{"):
        try:
            obj = json.loads(s)
            prov = obj.get("providerID") or obj.get("provider") or ""
            mid = obj.get("id") or obj.get("model") or ""
            var = obj.get("variant")
            label = f"{prov}/{mid}" if prov and mid else (mid or prov or "unknown")
            if var:
                label = f"{label}#{var}"
            return label
        except json.JSONDecodeError:
            return s[:80]
    return s[:80]


def _normalize_repo_label(directory: str | None) -> str:
    if not directory:
        return "unknown"
    p = directory.rstrip("/")
    home = str(Path.home())
    if p == home:
        return "~"
    if p.startswith(home + "/"):
        rel = p[len(home) + 1 :]
        parts = rel.split("/")
        if len(parts) >= 3 and parts[0].lower() == "projects":
            return "/".join(parts[:3])
        if parts[0] == ".config" and len(parts) >= 2:
            return "/".join(parts[:2])
        return "/".join(parts[:2])
    return Path(p).name or "unknown"


def _extract_edited_path(tool_name: str, state: dict[str, Any]) -> str | None:
    if tool_name not in _EDIT_TOOLS:
        return None
    inp = state.get("input") or {}
    if not isinstance(inp, dict):
        return None
    for key in ("filePath", "path", "file_path", "target"):
        val = inp.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _open_ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def extract_opencode_sessions(
    db_path: Path,
    *,
    days: int = 14,
    now_ms: float | None = None,
    include_subagents: bool = False,
) -> list[dict[str, Any]]:
    """Read-only extraction of OpenCode ``session_v2`` trajectories."""
    if not db_path.exists():
        return []
    now_ts = now_ms if now_ms is not None else datetime.now(timezone.utc).timestamp() * 1000.0
    cutoff_ms = now_ts - days * 86_400_000.0

    conn = _open_ro(db_path)
    try:
        cur = conn.cursor()
        tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "session_v2" not in tables:
            return []

        where_parent = "" if include_subagents else " AND (parent_id IS NULL OR parent_id = '')"
        sess_rows = cur.execute(
            f"""
            SELECT id, parent_id, directory, title, agent, model, cost,
                   tokens_input, tokens_output, tokens_reasoning,
                   tokens_cache_read, tokens_cache_write,
                   time_created, time_updated, idle_outcome, time_suspended
            FROM session_v2
            WHERE time_updated >= ? {where_parent}
            ORDER BY time_created ASC
            """,
            (cutoff_ms,),
        ).fetchall()
        if not sess_rows:
            return []

        sess_ids = [r[0] for r in sess_rows]
        # Gather assistant message sequences per session
        msg_stats: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"assistant_turns": 0, "user_turns": 0, "msg_seq": {}}
        )
        chunk = 400
        for i in range(0, len(sess_ids), chunk):
            batch = sess_ids[i : i + chunk]
            qmarks = ",".join("?" for _ in batch)
            for mid, sid, mtype, seq in cur.execute(
                f"SELECT id, session_id, type, seq FROM session_message WHERE session_id IN ({qmarks}) ORDER BY seq ASC",
                batch,
            ):
                st = msg_stats[sid]
                if mtype == "assistant":
                    st["assistant_turns"] += 1
                    st["msg_seq"][mid] = st["assistant_turns"]
                elif mtype == "user":
                    st["user_turns"] += 1

        part_stats: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "tool_calls": 0,
                "tool_errors": 0,
                "shell_calls": 0,
                "explore_calls": 0,
                "edit_calls": 0,
                "first_edit_turn": None,
                "edited_files": set(),
                "error_kinds": Counter(),
            }
        )
        for i in range(0, len(sess_ids), chunk):
            batch = sess_ids[i : i + chunk]
            qmarks = ",".join("?" for _ in batch)
            for sid, mid, data_raw in cur.execute(
                f"SELECT session_id, message_id, data FROM session_part WHERE type='tool' AND session_id IN ({qmarks}) ORDER BY time_created ASC, ordinal ASC",
                batch,
            ):
                try:
                    obj = json.loads(data_raw)
                except (json.JSONDecodeError, TypeError):
                    continue
                ps = part_stats[sid]
                name = str(obj.get("name") or obj.get("tool") or "?")
                st = obj.get("state") or {}
                ps["tool_calls"] += 1
                if name in ("shell", "bash"):
                    ps["shell_calls"] += 1
                if name in _EXPLORE_TOOLS:
                    ps["explore_calls"] += 1
                if name in _EDIT_TOOLS:
                    ps["edit_calls"] += 1
                    turn_idx = msg_stats[sid]["msg_seq"].get(mid)
                    if turn_idx is not None:
                        prev = ps["first_edit_turn"]
                        if prev is None or turn_idx < prev:
                            ps["first_edit_turn"] = turn_idx
                    ep = _extract_edited_path(name, st)
                    if ep:
                        ps["edited_files"].add(ep)
                if st.get("status") == "error":
                    ps["tool_errors"] += 1
                    err = st.get("error")
                    ek = err.get("type", "error") if isinstance(err, dict) else "error"
                    ps["error_kinds"][str(ek)] += 1

        records: list[dict[str, Any]] = []
        for r in sess_rows:
            (
                sid, parent_id, directory, title, agent, model_raw, cost,
                t_in, t_out, t_reas, t_cr, t_cw, t_created, t_updated,
                idle_outcome, time_suspended,
            ) = r
            ms = msg_stats[sid]
            ps = part_stats[sid]
            tin = int(t_in or 0)
            tout = int(t_out or 0)
            treas = int(t_reas or 0)
            tcr = int(t_cr or 0)
            tcw = int(t_cw or 0)
            denom = tin + tcr
            cache_hit = round(tcr / denom, 4) if denom > 0 else None

            dur_ms = max(0.0, float((t_updated or 0) - (t_created or 0))) if t_created and t_updated else None
            cohort = classify_cohort(directory, title, ps["tool_calls"])

            # Honest outcome mapping: suspended/aborted/errored sessions count against pass
            outcome = str(idle_outcome or "").lower()
            if time_suspended:
                status = "blocked"
            elif outcome in ("error", "failed"):
                status = "error"
            elif outcome in ("aborted", "cancelled"):
                status = "fail"
            elif ms["assistant_turns"] == 0:
                status = "blocked"
            elif ps["tool_calls"] > 0 and ps["tool_errors"] == ps["tool_calls"]:
                status = "error"
            else:
                status = "pass"

            first_edit_turn = ps["first_edit_turn"]
            pre_edit_turns = (first_edit_turn - 1) if first_edit_turn is not None else None

            records.append(
                {
                    "harness": "opencode",
                    "session_id": sid,
                    "is_subagent": bool(parent_id),
                    "cohort": cohort,
                    "repo": _normalize_repo_label(directory),
                    "agent": str(agent or "unknown"),
                    "model": _parse_model_label(model_raw),
                    "title_redacted_hint": _title_flags(title),
                    "status": status,
                    "start_ms": float(t_created) if t_created is not None else None,
                    "end_ms": float(t_updated) if t_updated is not None else None,
                    "duration_ms": dur_ms,
                    "remote_turns": ms["assistant_turns"],
                    "pre_edit_turns": pre_edit_turns,
                    "tool_calls": ps["tool_calls"],
                    "tool_errors": ps["tool_errors"],
                    "shell_calls": ps["shell_calls"],
                    "explore_calls": ps["explore_calls"],
                    "edit_calls": ps["edit_calls"],
                    "edited_files": sorted(ps["edited_files"]),
                    "tokens_in": tin,
                    "tokens_out": tout,
                    "tokens_reasoning": treas,
                    "tokens_cache_read": tcr,
                    "tokens_cache_write": tcw,
                    "kv_cache_hit_rate": cache_hit,
                    "estimated_cost_usd": float(cost or 0.0),
                    "is_fix_like": bool(_REWORK_TITLE_RE.search(title or "")),
                    "rework_24h": False,
                }
            )
        return records
    finally:
        conn.close()


def _title_flags(title: str | None) -> str:
    """Privacy-safe structural classification of a title without copying sensitive text."""
    t = (title or "").strip()
    if not t:
        return "empty"
    if _REWORK_TITLE_RE.search(t):
        return "fix_or_debug"
    if re.search(r"\b(?:review|audit|check|verify)\b", t, re.I):
        return "review_or_audit"
    if re.search(r"\b(?:perf|optimi|speed|bench|ratchet)\b", t, re.I):
        return "perf"
    return "feature_or_general"


def extract_t3_runs(
    db_path: Path,
    *,
    days: int = 14,
    now_ms: float | None = None,
) -> list[dict[str, Any]]:
    """Read-only extraction of T3 Code ``statev2.sqlite`` runs."""
    if not db_path.exists():
        return []
    now_dt = (
        datetime.fromtimestamp(now_ms / 1000.0, tz=timezone.utc)
        if now_ms is not None
        else datetime.now(timezone.utc)
    )
    cutoff_iso = (now_dt - timedelta(days=days)).isoformat()

    conn = _open_ro(db_path)
    try:
        cur = conn.cursor()
        tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "orchestration_v2_projection_runs" not in tables:
            return []

        thread_titles: dict[str, str] = {}
        if "orchestration_v2_projection_threads" in tables:
            for tid, title in cur.execute(
                "SELECT thread_id, title FROM orchestration_v2_projection_threads"
            ):
                thread_titles[tid] = str(title or "")

        run_rows = cur.execute(
            """
            SELECT run_id, thread_id, provider_instance_id, status,
                   requested_at, completed_at, payload_json
            FROM orchestration_v2_projection_runs
            WHERE requested_at >= ?
            ORDER BY requested_at ASC
            """,
            (cutoff_iso,),
        ).fetchall()
        if not run_rows:
            return []

        # Count turn items per run
        item_counts: dict[str, dict[str, int]] = defaultdict(lambda: {"items": 0, "assistant": 0})
        if "orchestration_v2_projection_turn_items" in tables:
            run_ids = [r[0] for r in run_rows]
            for i in range(0, len(run_ids), 400):
                batch = run_ids[i : i + 400]
                qmarks = ",".join("?" for _ in batch)
                for rid, kind in cur.execute(
                    f"SELECT run_id, type FROM orchestration_v2_projection_turn_items WHERE run_id IN ({qmarks})",
                    batch,
                ):
                    item_counts[rid]["items"] += 1
                    if kind == "assistant_message":
                        item_counts[rid]["assistant"] += 1

        records: list[dict[str, Any]] = []
        for rid, tid, prov, raw_status, req_at, comp_at, payload_raw in run_rows:
            model = "unknown"
            try:
                pj = json.loads(payload_raw or "{}")
                model = (
                    pj.get("executedModel")
                    or pj.get("model")
                    or (pj.get("modelSelection") or {}).get("model")
                    or "unknown"
                )
            except (json.JSONDecodeError, TypeError):
                pass
            title = thread_titles.get(tid, "")
            start_ms = _parse_iso_ms(req_at)
            end_ms = _parse_iso_ms(comp_at)
            dur_ms = max(0.0, end_ms - start_ms) if start_ms is not None and end_ms is not None else None
            st_lower = str(raw_status or "").lower()
            if st_lower == "completed":
                status = "pass"
            elif st_lower in ("failed", "error"):
                status = "error"
            elif st_lower in ("cancelled", "interrupted", "rolled_back"):
                status = "fail"
            else:
                status = "blocked"

            ic = item_counts[rid]
            cohort = classify_cohort(None, title, ic["items"])
            records.append(
                {
                    "harness": "t3",
                    "session_id": rid,
                    "thread_id": tid,
                    "is_subagent": False,
                    "cohort": cohort,
                    "repo": "t3-workspace",
                    "agent": str(prov or "t3"),
                    "model": f"{prov}/{model}" if prov else str(model),
                    "title_redacted_hint": _title_flags(title),
                    "status": status,
                    "start_ms": start_ms,
                    "end_ms": end_ms,
                    "duration_ms": dur_ms,
                    "remote_turns": ic["assistant"],
                    "pre_edit_turns": None,
                    "tool_calls": max(0, ic["items"] - ic["assistant"]),
                    "tool_errors": 0,
                    "shell_calls": 0,
                    "explore_calls": 0,
                    "edit_calls": 0,
                    "edited_files": [],
                    "tokens_in": None,
                    "tokens_out": None,
                    "tokens_reasoning": None,
                    "tokens_cache_read": None,
                    "tokens_cache_write": None,
                    "kv_cache_hit_rate": None,
                    "estimated_cost_usd": None,
                    "is_fix_like": bool(_REWORK_TITLE_RE.search(title)),
                    "rework_24h": False,
                }
            )
        return records
    finally:
        conn.close()


def annotate_corrective_rework(records: list[dict[str, Any]], window_hours: float = 24.0) -> int:
    """Flag real sessions whose edited files required a fix-like follow-up within 24h."""
    window_ms = window_hours * 3_600_000.0
    real_edits = [r for r in records if r["cohort"] == "real" and r["edited_files"] and r["start_ms"] is not None]
    real_edits.sort(key=lambda r: float(r["start_ms"]))

    flagged = 0
    for idx, rec in enumerate(real_edits):
        files = set(rec["edited_files"])
        end_t = float(rec["end_ms"] or rec["start_ms"])
        for nxt in real_edits[idx + 1 :]:
            nxt_start = float(nxt["start_ms"])
            if nxt_start - end_t > window_ms:
                break
            if nxt["repo"] != rec["repo"]:
                continue
            if nxt["is_fix_like"] and (files & set(nxt["edited_files"])):
                rec["rework_24h"] = True
                flagged += 1
                break
    return flagged


def to_run_records(records: list[dict[str, Any]], run_label: str = "local-ttco") -> list[RunRecord]:
    """Project local trajectories into validated ``runlens.run_record/v1`` records."""
    out: list[RunRecord] = []
    for rec in records:
        status = rec["status"]
        gate = "rejected_then_fixed" if rec.get("rework_24h") else ("approved" if status == "pass" else "none")
        raw = {
            "schema": RUN_SCHEMA,
            "run_id": f"{rec['harness']}:{rec['session_id']}",
            "run_label": run_label,
            "config": {
                "harness": rec["harness"],
                "cohort": rec["cohort"],
                "repo": rec["repo"],
                "model": rec["model"],
                "agent": rec["agent"],
                "remote_turns": rec["remote_turns"],
                "pre_edit_turns": rec["pre_edit_turns"],
                "kv_cache_hit_rate": rec["kv_cache_hit_rate"],
                "rework_24h": rec["rework_24h"],
            },
            "task_id": f"{rec['cohort']}:{rec['harness']}:{rec['session_id']}",
            "worker_id": rec["agent"],
            "status": status,
            "gate_verdict": gate,
            "retries": int(rec.get("tool_errors") or 0),
            "start_ms": rec["start_ms"],
            "end_ms": rec["end_ms"],
            "duration_ms": rec["duration_ms"],
            "tokens_in": rec["tokens_in"],
            "tokens_out": rec["tokens_out"],
            "estimated_cost_usd": rec["estimated_cost_usd"],
            "tool_calls": rec["tool_calls"],
            "failure_reason": "corrective_rework_24h" if rec.get("rework_24h") else None,
            "spans": [],
        }
        out.append(validate_run_dict(raw))
    return out


def _summarize_bucket(items: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(items)
    passed = sum(1 for r in items if r["status"] == "pass")
    failed = sum(1 for r in items if r["status"] in ("fail", "error", "timeout"))
    blocked = sum(1 for r in items if r["status"] == "blocked")
    rework = sum(1 for r in items if r.get("rework_24h"))
    clean_correct = sum(1 for r in items if r["status"] == "pass" and not r.get("rework_24h"))

    durs = [r["duration_ms"] for r in items if r["duration_ms"] is not None]
    turns = [r["remote_turns"] for r in items if r["remote_turns"] is not None and r["remote_turns"] > 0]
    pre_edits = [r["pre_edit_turns"] for r in items if r["pre_edit_turns"] is not None]
    t_in = sum(r["tokens_in"] or 0 for r in items)
    t_cr = sum(r["tokens_cache_read"] or 0 for r in items)
    t_out = sum(r["tokens_out"] or 0 for r in items)
    t_err = sum(r["tool_errors"] or 0 for r in items)
    t_calls = sum(r["tool_calls"] or 0 for r in items)

    return {
        "sessions": n,
        "passed": passed,
        "failed_or_errored": failed,
        "blocked_or_abandoned": blocked,
        "rework_24h": rework,
        "clean_correct_rate": round(clean_correct / n, 4) if n else None,
        "p50_duration_ms": round(percentile(durs, 0.50), 1) if durs else None,
        "p95_duration_ms": round(percentile(durs, 0.95), 1) if durs else None,
        "p50_remote_turns": percentile(turns, 0.50),
        "p50_pre_edit_turns": percentile(pre_edits, 0.50),
        "pre_edit_sample_n": len(pre_edits),
        "tool_calls": t_calls,
        "tool_errors": t_err,
        "tool_error_rate": round(t_err / t_calls, 4) if t_calls else None,
        "tokens_in_fresh": t_in,
        "tokens_cache_read": t_cr,
        "tokens_out": t_out,
        "kv_cache_hit_rate": round(t_cr / (t_in + t_cr), 4) if (t_in + t_cr) > 0 else None,
    }


def build_ttco_report(
    records: list[dict[str, Any]],
    *,
    days: int,
    sources: dict[str, str],
) -> dict[str, Any]:
    """Build a cohort-separated Time-to-Correct-Outcome report."""
    rework_count = annotate_corrective_rework(records)

    by_cohort: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_harness_cohort: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_real_model: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for rec in records:
        by_cohort[rec["cohort"]].append(rec)
        by_harness_cohort[f"{rec['harness']}:{rec['cohort']}"].append(rec)
        if rec["cohort"] == "real":
            by_real_model[rec["model"]].append(rec)

    top_models = sorted(by_real_model.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:12]

    return {
        "schema": TTCO_REPORT_SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_days": days,
        "sources": sources,
        "totals": {
            "records": len(records),
            "rework_24h_flagged": rework_count,
            "cohorts": {k: len(v) for k, v in sorted(by_cohort.items())},
        },
        "by_cohort": {k: _summarize_bucket(v) for k, v in sorted(by_cohort.items())},
        "by_harness_cohort": {k: _summarize_bucket(v) for k, v in sorted(by_harness_cohort.items())},
        "real_by_model": {k: _summarize_bucket(v) for k, v in top_models},
    }


def ingest_local(
    *,
    opencode_db: Path | None = None,
    t3_db: Path | None = None,
    days: int = 14,
    include_subagents: bool = False,
    now_ms: float | None = None,
) -> tuple[list[RunRecord], dict[str, Any], list[dict[str, Any]]]:
    """Ingest local OpenCode + T3 databases read-only into RunRecords + TTCO report."""
    home = Path.home()
    oc_path = opencode_db if opencode_db is not None else (home / ".local/share/opencode/opencode.db")
    t3_path = t3_db if t3_db is not None else (home / ".t3/userdata/statev2.sqlite")

    records: list[dict[str, Any]] = []
    sources: dict[str, str] = {}
    if oc_path and oc_path.exists():
        sources["opencode_db"] = str(oc_path)
        records.extend(
            extract_opencode_sessions(
                oc_path, days=days, now_ms=now_ms, include_subagents=include_subagents
            )
        )
    if t3_path and t3_path.exists():
        sources["t3_db"] = str(t3_path)
        records.extend(extract_t3_runs(t3_path, days=days, now_ms=now_ms))

    report = build_ttco_report(records, days=days, sources=sources)
    run_records = to_run_records(records)
    return run_records, report, records
