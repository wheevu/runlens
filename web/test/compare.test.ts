import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { compareRuns, resolveComparison, summarize } from "../src/compare.ts";

const rec = (taskId, status, over = {}) => ({
  schema: "runlens.run_record/v1", run_id: "run", run_label: "",
  config: {}, task_id: taskId, seed: 42, worker_id: "w", status,
  gate_verdict: status === "pass" ? "approved" : "none", retries: 0,
  start_ms: 0, end_ms: 1000, duration_ms: 1000, tokens_in: 100, tokens_out: 10,
  estimated_cost_usd: 0.001, workspace_disk_mb: 1, peak_rss_mb: 100,
  tool_calls: 1, failure_reason: null, spans: [], ...over,
});

const mkRun = (id, statuses) => ({
  run_id: id, run_label: id, config: {},
  records: statuses.map((status, i) => rec(`T-${String(i + 1).padStart(3, "0")}`, status, { run_id: id })),
});

const tasksFor = (n) => Array.from({ length: n }, (_, i) => ({
  schema: "runlens.task/v1", task_id: `T-${String(i + 1).padStart(3, "0")}`,
  split: "eval", domain: "systems", title: `Task ${i + 1}`, prompt: "p",
  expected_checks: [], license: "MIT", source_origin: "", difficulty: "",
}));

const loadJsonl = (url) => readFileSync(url, "utf8").split("\n")
  .filter((line) => line.trim()).map((line) => JSON.parse(line));

test("blocked tasks cannot hide behind a determinate pass rate", () => {
  const a = mkRun("run-a", [...Array(8).fill("pass"), "fail", "fail"]);
  const b = mkRun("run-b", [...Array(5).fill("pass"), ...Array(5).fill("blocked")]);
  const cmp = compareRuns(a, b, tasksFor(10));
  assert.equal(cmp.summary_a.pass_rate, 0.8);
  assert.equal(cmp.summary_b.pass_rate, 1);
  assert.equal(cmp.summary_b.success_rate, 0.5);
  assert.equal(cmp.summary_b.coverage, 0.5);
  assert.equal(cmp.verdict, "fail");
  assert.ok(cmp.verdict_reasons.includes("coverage_drop"));
  assert.ok(cmp.verdict_reasons.includes("success_rate_drop"));
  assert.ok(cmp.verdict_reasons.includes("regressions"));
  assert.deepEqual(cmp.task_diffs.filter((d) => d.transition === "regressed").map((d) => d.task_id), ["T-006", "T-007", "T-008"]);
});

test("coverage loss fails when pass rate is unchanged", () => {
  const a = mkRun("run-a", [...Array(8).fill("pass"), "fail", "fail"]);
  const b = mkRun("run-b", [...Array(4).fill("pass"), "fail", ...Array(5).fill("blocked")]);
  const cmp = compareRuns(a, b, tasksFor(10));
  assert.equal(cmp.summary_b.pass_rate, 0.8);
  assert.ok(cmp.verdict_reasons.includes("coverage_drop"));
  assert.ok(!cmp.verdict_reasons.includes("pass_rate_drop"));
  assert.equal(cmp.verdict, "fail");
});

test("insufficient evidence fails instead of passing", () => {
  const a = mkRun("run-a", Array(10).fill("pass"));
  const b = mkRun("run-b", [...Array(3).fill("pass"), ...Array(7).fill("blocked")]);
  const cmp = compareRuns(a, b, tasksFor(10));
  assert.equal(cmp.summary_b.determinate_tasks, 3);
  assert.equal(cmp.summary_b.pass_rate, null);
  assert.ok(cmp.verdict_reasons.includes("insufficient_evidence"));
  assert.equal(cmp.verdict, "fail");
});

test("missing and duplicate task ids fail the gate", () => {
  const a = mkRun("run-a", Array(5).fill("pass"));
  const b = mkRun("run-b", Array(5).fill("pass"));
  assert.ok(compareRuns(a, { ...b, records: b.records.slice(0, 4) }, tasksFor(5), 3).verdict_reasons.includes("missing_tasks"));
  const dup = { ...b, records: [...b.records, rec("T-001", "pass")] };
  assert.deepEqual(compareRuns(a, dup, tasksFor(5)).verdict_reasons, ["duplicate_tasks"]);
});

test("planned tasks absent from both runs reduce coverage and fail", () => {
  const a = mkRun("run-a", Array(5).fill("pass"));
  const b = mkRun("run-b", Array(5).fill("pass"));
  const cmp = compareRuns(a, b, tasksFor(10));
  assert.equal(cmp.summary_a.planned_tasks_total, 10);
  assert.equal(cmp.summary_a.coverage, 0.5);
  assert.equal(cmp.summary_b.coverage, 0.5);
  assert.equal(cmp.summary_b.success_rate, 0.5);
  assert.equal(cmp.summary_b.pass_rate, 1);
  assert.equal(cmp.verdict, "fail");
  assert.deepEqual(cmp.verdict_reasons, ["planned_absent_tasks"]);
  // Distinct from "missing": observed sets agree, so that difference is empty.
  assert.deepEqual(cmp.task_integrity.missing, []);
  assert.deepEqual(cmp.task_integrity.planned_absent, ["T-006", "T-007", "T-008", "T-009", "T-010"]);
  assert.equal(cmp.task_integrity.planned_total, 10);
});

test("full planned manifest passes and one-sided tasks are missing, not planned-absent", () => {
  const a = mkRun("run-a", Array(5).fill("pass"));
  const b = mkRun("run-b", Array(5).fill("pass"));
  const ok = compareRuns(a, b, tasksFor(5));
  assert.equal(ok.summary_a.coverage, 1);
  assert.deepEqual(ok.task_integrity.planned_absent, []);
  assert.equal(ok.verdict, "pass");
  const oneSided = compareRuns(a, mkRun("run-c", Array(10).fill("pass")), tasksFor(10));
  assert.equal(oneSided.summary_a.coverage, 0.5);
  assert.equal(oneSided.summary_b.coverage, 1);
  assert.deepEqual(oneSided.task_integrity.missing, ["T-006", "T-007", "T-008", "T-009", "T-010"]);
  assert.deepEqual(oneSided.task_integrity.planned_absent, []);
  assert.ok(oneSided.verdict_reasons.includes("missing_tasks"));
  assert.ok(!oneSided.verdict_reasons.includes("planned_absent_tasks"));
  assert.equal(oneSided.verdict, "fail");
});

test("a regression fails even when success and coverage hold", () => {
  const a = mkRun("run-a", [...Array(9).fill("pass"), "fail"]);
  const b = mkRun("run-b", ["fail", ...Array(9).fill("pass")]);
  const cmp = compareRuns(a, b, tasksFor(10));
  assert.equal(cmp.summary_a.success_rate, cmp.summary_b.success_rate);
  assert.equal(cmp.summary_a.coverage, cmp.summary_b.coverage);
  assert.deepEqual(cmp.verdict_reasons, ["regressions"]);
});

test("a genuine improvement still passes", () => {
  const a = mkRun("run-a", [...Array(7).fill("pass"), ...Array(3).fill("fail")]);
  const b = mkRun("run-b", [...Array(9).fill("pass"), "fail"]);
  const cmp = compareRuns(a, b, tasksFor(10));
  assert.equal(cmp.verdict, "pass");
  assert.deepEqual(cmp.verdict_reasons, []);
});

test("fixture parity matches the Python compare verdicts", () => {
  const base = loadJsonl(new URL("../../fixtures/run_baseline.jsonl", import.meta.url));
  const opt = loadJsonl(new URL("../../fixtures/run_optimized.jsonl", import.meta.url));
  const ctx = loadJsonl(new URL("../../fixtures/run_context_budget.jsonl", import.meta.url));
  const tasks = loadJsonl(new URL("../../fixtures/dataset_tasks.jsonl", import.meta.url));
  const asRun = (id, records) => ({ run_id: id, run_label: id, config: {}, records });
  assert.equal(compareRuns(asRun("b", base), asRun("o", opt), tasks).verdict, "pass");
  const fail = compareRuns(asRun("o", opt), asRun("c", ctx), tasks);
  assert.equal(fail.verdict, "fail");
  assert.deepEqual(fail.task_diffs.filter((d) => d.transition === "regressed").map((d) => d.task_id).sort(), ["T-012", "T-015"]);
});

test("precomputed bundle receipts are authoritative", () => {
  const a = mkRun("run-a", [...Array(8).fill("pass"), "fail", "fail"]);
  const b = mkRun("run-b", [...Array(5).fill("pass"), ...Array(5).fill("blocked")]);
  const tasks = tasksFor(10);
  const computed = compareRuns(a, b, tasks);
  const receipt = { ...computed, run_a_id: a.run_id, run_b_id: b.run_id };
  const bundle = { tasks, comparisons: { pair: receipt } };
  assert.equal(resolveComparison(bundle, a, b), receipt);
});

test("incompatible precomputed receipts fail clearly", () => {
  const a = mkRun("run-a", Array(5).fill("pass"));
  const b = mkRun("run-b", Array(5).fill("pass"));
  const tasks = tasksFor(5);
  const computed = { ...compareRuns(a, b, tasks), run_a_id: a.run_id, run_b_id: b.run_id };
  const missingField = { ...computed, summary_b: { ...computed.summary_b } };
  delete missingField.summary_b.success_rate;
  assert.throws(() => resolveComparison({ tasks, comparisons: { pair: missingField } }, a, b), /rebuild/i);
  const stale = { ...computed, summary_a: { ...computed.summary_a, tasks_total: 99 } };
  assert.throws(() => resolveComparison({ tasks, comparisons: { pair: stale } }, a, b), /stale/i);
  const noIds = { ...computed };
  delete noIds.run_a_id;
  assert.throws(() => resolveComparison({ tasks, comparisons: { pair: noIds } }, a, b), /lacks run_a_id/);
});

test("generated bundle comparisons resolve authoritatively", () => {
  const bundle = JSON.parse(readFileSync(new URL("../public/data/bundle.json", import.meta.url), "utf8"));
  const runs = new Map(bundle.runs.map((r) => [r.run_id, r]));
  for (const [key, receipt] of Object.entries(bundle.comparisons)) {
    const a = runs.get(receipt.run_a_id);
    const b = runs.get(receipt.run_b_id);
    assert.ok(a && b, `${key} references unknown runs`);
    assert.equal(resolveComparison(bundle, a, b), receipt);
  }
});

test("summarize counts blocked work outside coverage", () => {
  const summary = summarize(mkRun("run", ["pass", "fail", "error", "timeout", "blocked"]));
  assert.equal(summary.tasks_total, 5);
  assert.equal(summary.determinate_tasks, 4);
  assert.equal(summary.blocked, 1);
  assert.equal(summary.coverage, 0.8);
  assert.equal(summary.success_rate, 0.2);
});
