"""Unit tests for read-only local OpenCode + T3 TTCO ingestion."""

import json
import sqlite3
from pathlib import Path

from runlens.cli import main
from runlens.ingest_local import classify_cohort, ingest_local
from runlens.schema import load_runs


def _seed_opencode_db(path: Path, now_ms: int) -> None:
    conn = sqlite3.connect(path)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE session_v2 (
            id TEXT PRIMARY KEY, parent_id TEXT, directory TEXT, title TEXT,
            agent TEXT, model TEXT, cost REAL,
            tokens_input INTEGER, tokens_output INTEGER, tokens_reasoning INTEGER,
            tokens_cache_read INTEGER, tokens_cache_write INTEGER,
            time_created INTEGER, time_updated INTEGER,
            idle_outcome TEXT, time_suspended INTEGER
        )
        """
    )
    cur.execute(
        "CREATE TABLE session_message (id TEXT PRIMARY KEY, session_id TEXT, type TEXT, seq INTEGER)"
    )
    cur.execute(
        "CREATE TABLE session_part (message_id TEXT, session_id TEXT, ordinal INTEGER, type TEXT, time_created INTEGER, data TEXT)"
    )

    # 1. Real feature session editing lib/foo.ts after 2 exploration assistant turns
    s1_start = now_ms - 5 * 3_600_000
    cur.execute(
        "INSERT INTO session_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "ses_real_1", None, "/Users/test/Projects/systems/app", "Add caching layer",
            "build", '{"id":"deepseek-v4.1-flash","providerID":"tokenrouter","variant":"high"}', 0.0,
            10_000, 1_500, 500, 90_000, 0, s1_start, s1_start + 45_000, "completed", None,
        ),
    )
    cur.executemany(
        "INSERT INTO session_message VALUES (?,?,?,?)",
        [
            ("m1", "ses_real_1", "assistant", 1),
            ("m2", "ses_real_1", "assistant", 2),
            ("m3", "ses_real_1", "assistant", 3),
        ],
    )
    cur.executemany(
        "INSERT INTO session_part VALUES (?,?,?,?,?,?)",
        [
            ("m1", "ses_real_1", 0, "tool", s1_start + 1000, json.dumps({"name": "grep", "state": {"status": "completed"}})),
            ("m2", "ses_real_1", 0, "tool", s1_start + 5000, json.dumps({"name": "read", "state": {"status": "completed"}})),
            ("m3", "ses_real_1", 0, "tool", s1_start + 9000, json.dumps({"name": "edit", "state": {"status": "completed", "input": {"filePath": "lib/foo.ts"}}})),
        ],
    )

    # 2. Follow-up fix session within 24h touching the same file -> triggers rework_24h on ses_real_1
    s2_start = now_ms - 2 * 3_600_000
    cur.execute(
        "INSERT INTO session_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "ses_real_2", None, "/Users/test/Projects/systems/app", "Fix regression in cache key",
            "build", '{"id":"deepseek-v4.1-flash","providerID":"tokenrouter","variant":"high"}', 0.0,
            5_000, 800, 200, 45_000, 0, s2_start, s2_start + 20_000, "completed", None,
        ),
    )
    cur.execute("INSERT INTO session_message VALUES (?,?,?,?)", ("m4", "ses_real_2", "assistant", 1))
    cur.execute(
        "INSERT INTO session_part VALUES (?,?,?,?,?,?)",
        ("m4", "ses_real_2", 0, "tool", s2_start + 2000, json.dumps({"name": "edit", "state": {"status": "completed", "input": {"filePath": "lib/foo.ts"}}})),
    )

    # 3. Eval workspace session -> must be isolated into 'eval' cohort
    s3_start = now_ms - 3_600_000
    cur.execute(
        "INSERT INTO session_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "ses_eval_1", None, "/Users/test/HUB/Environment/domain-coordination/workspaces/native-iii-20261218/repo",
            "clean-lane:lane-parser", "build", '{"id":"deepseek-v4.1-flash","providerID":"opencode-go"}', 0.0,
            2_000, 300, 100, 8_000, 0, s3_start, s3_start + 8_000, "completed", None,
        ),
    )
    cur.execute("INSERT INTO session_message VALUES (?,?,?,?)", ("m5", "ses_eval_1", "assistant", 1))

    # 4. Smoke ping session -> 'smoke' cohort
    cur.execute(
        "INSERT INTO session_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "ses_smoke_1", None, "/Users/test", "Reply only with OK",
            "build", '{"id":"deepseek-v4.1-flash-fast","providerID":"opencode-go"}', 0.0,
            500, 5, 0, 0, 0, s3_start, s3_start + 1_000, "completed", None,
        ),
    )
    cur.execute("INSERT INTO session_message VALUES (?,?,?,?)", ("m6", "ses_smoke_1", "assistant", 1))

    conn.commit()
    conn.close()


def _seed_t3_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    cur = conn.cursor()
    cur.execute("CREATE TABLE orchestration_v2_projection_threads (thread_id TEXT PRIMARY KEY, title TEXT)")
    cur.execute(
        """
        CREATE TABLE orchestration_v2_projection_runs (
            run_id TEXT PRIMARY KEY, thread_id TEXT, provider_instance_id TEXT,
            status TEXT, requested_at TEXT, completed_at TEXT, payload_json TEXT
        )
        """
    )
    cur.execute("CREATE TABLE orchestration_v2_projection_turn_items (run_id TEXT, type TEXT)")
    cur.execute("INSERT INTO orchestration_v2_projection_threads VALUES (?,?)", ("th1", "Harden parser"))
    cur.execute(
        "INSERT INTO orchestration_v2_projection_runs VALUES (?,?,?,?,?,?,?)",
        (
            "run1", "th1", "codex", "completed",
            "2026-12-26T10:00:00Z", "2026-12-26T10:02:00Z",
            json.dumps({"executedModel": "gpt-6.3-astra"}),
        ),
    )
    cur.execute(
        "INSERT INTO orchestration_v2_projection_runs VALUES (?,?,?,?,?,?,?)",
        (
            "run2", "th1", "codex", "failed",
            "2026-12-26T11:00:00Z", "2026-12-26T11:01:00Z",
            json.dumps({"model": "gpt-6.3-astra"}),
        ),
    )
    cur.executemany(
        "INSERT INTO orchestration_v2_projection_turn_items VALUES (?,?)",
        [("run1", "assistant_message"), ("run1", "tool_call"), ("run2", "assistant_message")],
    )
    conn.commit()
    conn.close()


def test_cohort_classification():
    assert classify_cohort("/Users/u/HUB/Environment/domain-coordination/workspaces/native-iii/repo", "Fix bug") == "eval"
    assert classify_cohort("/Users/u/Projects/app", "clean-lane:lane-http") == "eval"
    assert classify_cohort("/Users/u", "Reply only with OK", 0) == "smoke"
    assert classify_cohort("/Users/u/Projects/app", "Refactor retry queue", 12) == "real"


def test_ingest_local_separates_cohorts_and_flags_rework(tmp_path):
    now_ms = 1_798_329_600_000  # 2026-12-27T00:00:00Z
    oc_db = tmp_path / "opencode.db"
    t3_db = tmp_path / "statev2.sqlite"
    _seed_opencode_db(oc_db, now_ms)
    _seed_t3_db(t3_db)

    run_records, report, raw = ingest_local(opencode_db=oc_db, t3_db=t3_db, days=7, now_ms=now_ms)
    assert len(run_records) == 6
    assert report["totals"]["cohorts"] == {"eval": 1, "real": 4, "smoke": 1}
    assert report["totals"]["rework_24h_flagged"] == 1

    real = report["by_cohort"]["real"]
    assert real["sessions"] == 4
    assert real["rework_24h"] == 1
    assert real["failed_or_errored"] == 1
    assert real["clean_correct_rate"] == 0.5  # 2 of 4 clean-pass (1 reworked, 1 failed)

    oc_real = report["by_harness_cohort"]["opencode:real"]
    assert oc_real["p50_pre_edit_turns"] in (0, 2)
    assert oc_real["kv_cache_hit_rate"] == 0.9

    # Verify CLI writes schema-valid runlens.run_record/v1 JSONL
    out_runs = tmp_path / "runs.jsonl"
    out_md = tmp_path / "report.md"
    rc = main(
        [
            "ingest-local",
            "--opencode-db", str(oc_db),
            "--t3-db", str(t3_db),
            "--days", "30",
            "--out-runs", str(out_runs),
            "--out", str(out_md),
            "--format", "md",
        ]
    )
    assert rc == 0
    loaded = load_runs(out_runs)
    assert len(loaded) == 6
    assert "Real vs Eval vs Smoke" in out_md.read_text(encoding="utf-8")
