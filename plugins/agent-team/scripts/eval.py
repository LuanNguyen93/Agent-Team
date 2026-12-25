#!/usr/bin/env python3
"""Agent Team Quantitative Evaluation & Regression Benchmark Engine.

Runs evaluations on:
1. Structural Invariants: Evaluates Agent prompt doctrines (Analyst, Architect, Frontend, Token Diet).
2. Routing & Triage: Evaluates request classification against ground truth benchmark dataset.

Usage:
    python3 scripts/eval.py [--offline] [--live] [--strict] [--strict-holdout] [--verbose]
"""

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from typing import List, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
EVALS_DIR = os.path.join(PLUGIN_ROOT, "evals")
DEFAULT_DATASET = os.path.join(EVALS_DIR, "benchmark.json")


def load_dataset(dataset_path: str) -> dict:
    if not os.path.exists(dataset_path):
        raise FileNotFoundError(f"Benchmark dataset not found at: {dataset_path}")
    with open(dataset_path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_text(rel_path: str) -> str:
    full_path = os.path.join(PLUGIN_ROOT, rel_path)
    if not os.path.exists(full_path):
        return ""
    with open(full_path, "r", encoding="utf-8") as f:
        return f.read()


def eval_structural_invariants(dataset: dict, verbose: bool = False) -> Tuple[int, int, List[str]]:
    """Evaluates agent prompt files against structural rubrics and required doctrines."""
    passed = 0
    total = 0
    failures = []

    rubrics = dataset.get("agent_rubrics", {})

    # 1. Analyst Invariants
    analyst_text = read_text("agents/analyst.md")
    brief_text = read_text("skills/artifact-templates/references/brief.md")
    combined_analyst = analyst_text + "\n" + brief_text

    analyst_checks = [
        ("Analyst: Business Invariants & Rules enforcement", r"Business Invariants|BR-\d+"),
        ("Analyst: Business State Machine transition matrix", r"Business State Machine|State Transition Matrix"),
        ("Analyst: Deprecations & Zero-Garbage Cleanup", r"Deprecation|Cleanup|dead code"),
        ("Analyst: Grounded trade-off decision framing", r"trade-off|concrete options"),
    ]

    for label, pattern in analyst_checks:
        total += 1
        if re.search(pattern, combined_analyst, re.IGNORECASE):
            passed += 1
            if verbose:
                print(f"  [PASS] {label}")
        else:
            failures.append(f"{label} missing matching pattern '{pattern}'")
            if verbose:
                print(f"  [FAIL] {label}")

    # 2. Architect Invariants
    architect_text = read_text("agents/architect.md")
    arch_doc_text = read_text("skills/artifact-templates/references/architecture.md")
    combined_arch = architect_text + "\n" + arch_doc_text

    architect_checks = [
        ("Architect: CTO Solution Options & Trade-Off Matrix (Option A/B/C)", r"Solution Options|CTO Trade-off Matrix|Option A"),
        ("Architect: Sync vs Async Workload Partitioning", r"Async|Background|Queue|Workers"),
        ("Architect: Database Indexing & Query Strategy", r"Indexing|composite indexes|N\+1"),
        ("Architect: Concurrency Control & Idempotency", r"Idempotency|optimistic locking"),
        ("Architect: Pragmatic TCO & Anti-Overengineering", r"Pragmatism|Overkill|scale you do not have"),
    ]

    for label, pattern in architect_checks:
        total += 1
        if re.search(pattern, combined_arch, re.IGNORECASE):
            passed += 1
            if verbose:
                print(f"  [PASS] {label}")
        else:
            failures.append(f"{label} missing matching pattern '{pattern}'")
            if verbose:
                print(f"  [FAIL] {label}")

    # 3. Frontend Craftsmanship & Design System Invariants
    frontend_text = read_text("agents/frontend-implementer.md")
    ux_text = read_text("agents/ux-designer.md")
    design_intel_text = read_text("skills/design-intelligence/SKILL.md")
    aesthetics_text = read_text("skills/design-intelligence/references/aesthetics.md")
    combined_fe = frontend_text + "\n" + ux_text + "\n" + design_intel_text + "\n" + aesthetics_text

    frontend_checks = [
        ("Frontend: 5 Mandatory States (Populated, Hover/Focus, Loading, Empty, Error)", r"5 mandatory states|Default / Populated.*Hover.*Loading.*Empty.*Error"),
        ("Frontend: CVA & Component Primitives Architecture", r"CVA|Class Variance Authority|Atomic Primitives"),
        ("Frontend: Presentational vs Container Component Separation", r"Presentational vs Container|Container.*Presentational"),
        ("Frontend: Defensive Runtime Validation (Zod)", r"Zod|validation|trust boundaries"),
        ("Frontend: WAI-ARIA & Keyboard Navigation", r"WAI-ARIA|keyboard|focus ring|accessibility"),
        ("Frontend: Zero Garbage / Anti-Patching Rule", r"Zero Garbage|Dead-Code Elimination"),
        ("Design: Point of view derived from the subject", r"point of view.*subject"),
        ("Design: Three directions, a person chooses", r"three (distinct )?directions.*person chooses"),
        ("Design: Floors on contrast, focus and reduced motion", r"floors.*contrast.*focus.*reduced.motion"),
        ("Frontend: Awesome DESIGN.md Reference Library & Clean-Room Contract", r"awesome-design-md.*DESIGN\.md"),
    ]

    for label, pattern in frontend_checks:
        total += 1
        if re.search(pattern, combined_fe, re.IGNORECASE | re.DOTALL):
            passed += 1
            if verbose:
                print(f"  [PASS] {label}")
        else:
            failures.append(f"{label} missing matching pattern '{pattern}'")
            if verbose:
                print(f"  [FAIL] {label}")

    # 4. Token Diet & Small Model Leverage Invariants
    context_text = read_text("skills/context-discipline/SKILL.md")
    qa_text = read_text("agents/qa-verifier.md")

    token_checks = [
        ("Context: Small Models (SLMs) Tiered Delegation", r"Small Models|haiku|flash|SLMs"),
        ("Context: Selective File Reading (No Full Dump)", r"Selective File|StartLine|Line ranges"),
        ("Context: Piped Output & Log Sanitization", r"Never allow raw log dumps|pipe or filter"),
        ("QA Verifier: Judgment on sonnet, gate execution delegated to run-gates.sh", r"model: sonnet[\s\S]*run-gates\.sh"),
    ]

    for label, pattern in token_checks:
        total += 1
        target_text = qa_text if "QA Verifier" in label else context_text
        if re.search(pattern, target_text, re.IGNORECASE):
            passed += 1
            if verbose:
                print(f"  [PASS] {label}")
        else:
            failures.append(f"{label} missing matching pattern '{pattern}'")
            if verbose:
                print(f"  [FAIL] {label}")

    # 5. Universal v0.8.0 Upgrade Invariants (Obsidian, Reflexion Two-Strike, Immutable Invariants, System One, Honesty)
    obsidian_text = read_text("skills/obsidian-second-brain/SKILL.md")
    pulse_text = read_text("skills/pulse-report/SKILL.md")
    arch_disc_text = read_text("skills/architecture-discipline/SKILL.md")
    rca_text = read_text("skills/debug-rca/SKILL.md")
    tdd_text = read_text("skills/tdd-discipline/SKILL.md")
    router_skill_text = read_text("skills/workflow-router/SKILL.md")
    report_disc_text = read_text("skills/handoff-contract/references/report-discipline.md")
    attrib_text = read_text("../../docs/ATTRIBUTION.md")

    v08_checks = [
        ("Obsidian Second Brain: Atomic distillation & 00-MOC", obsidian_text, r"obsidian_distill\.py|00-MOC\.md|\[\[wikilinks\]\]"),
        ("In-Flight Self-Correction: Two-Strike & Failed-Hypothesis Ledger", rca_text + "\n" + tdd_text, r"Two-Strike Rule.*Failed-Hypothesis Ledger"),
        ("Engineering Invariants: 7 Immutable Software Laws", arch_disc_text, r"7 Immutable Software Engineering Invariants|Parse, Don't Validate.*Make Illegal States Unrepresentable"),
        ("Modern Business Domains: AI, FinTech, Multi-Tenant SaaS", arch_disc_text, r"Modern Global Business Domain Invariants.*FinTech & Ledger Integrity"),
        ("Anti-Hype Single Fit-for-Purpose Solution Rule", arch_disc_text, r"Anti-Hype Single Fit-for-Purpose Solution|Do Not Follow the Crowd"),
        ("System One Small-Model Decision Matrix", router_skill_text, r"System One Small-Model Decision Matrix.*--offline"),
        ("Executive Human-Control & Radical Honesty Dashboard", report_disc_text, r"Executive Human-Control & Radical Honesty Dashboard.*Never hide failed attempts.*Failed-Hypothesis Ledger.*Loop line:"),
        ("Task & Checklist State Sync (RED-GREEN-REFACTOR-TICK)", tdd_text, r"TICK — atomic task & checklist state synchronization.*task_sync\.py"),
        ("Multi-Job Daily/Weekly Pulse Reporting", pulse_text, r"pulse_report\.py.*Copy-Paste Standup"),
        ("Big-Tech SSOT Docs & Zero Code Garbage Gate", read_text("skills/artifact-templates/SKILL.md") + "\n" + read_text("skills/quality-gates/SKILL.md"), r"Big-Tech SSOT & Anti-Doc-Sprawl Rule.*garbage_sweep\.py"),
        ("Distilled Attribution: Obsidian & Reflexion credited", attrib_text, r"kepano/obsidian-skills.*Reflexion"),
        ("Database Architecture: 8 Industrial Laws & ESR Indexing", read_text("skills/database-architecture/SKILL.md"), r"ESR.*UUIDv7.*TIMESTAMPTZ.*Transactional Outbox.*db_architecture_gate\.py"),
        ("Database Architecture: First-Principles Domain Truth, Snapshots, Aggregates & Engine Matrix", read_text("skills/database-architecture/SKILL.md"), r"Point-in-Time.*Snapshot.*Immutable.*Ledger.*Aggregate.*Workload-Driven Storage Engine"),
        ("Database Architecture: Wired into Architect & Architecture Template", combined_arch, r"database-architecture.*Point-in-Time.*Snapshot.*Access-Pattern"),
        ("Reuse: Use, then Extend, then Create", read_text("skills/code-navigation/SKILL.md"), r"\*\*Use\*\*.*\*\*Extend\*\*.*\*\*Create\*\*"),
        ("Reuse: Reviewer searches outside the diff", read_text("agents/reviewer.md"), r"outside the diff"),
    ]

    for label, text_blob, pattern in v08_checks:
        total += 1
        if re.search(pattern, text_blob, re.IGNORECASE | re.DOTALL):
            passed += 1
            if verbose:
                print(f"  [PASS] {label}")
        else:
            failures.append(f"{label} missing matching pattern '{pattern}'")
            if verbose:
                print(f"  [FAIL] {label}")

    return passed, total, failures


@dataclass
class RoutingScore:
    passed: int
    confident_wrong: int
    deferred: int
    total: int
    failures: List[str]


def eval_routing_benchmark(dataset: dict, live: bool = False, verbose: bool = False,
                           key: str = "routing_cases") -> RoutingScore:
    """Scores the routing cases under `key` with fast_router.classify_offline.

    A case passes on its expected_outcome, or, when it sets expect_unclassified,
    on a deferral (UNCLASSIFIED). A wrong definite outcome (confident wrong) and
    a deferral where an answer was expected are counted apart.
    """
    sys.path.insert(0, SCRIPT_DIR)
    import fast_router

    cases = dataset.get(key, [])
    score = RoutingScore(0, 0, 0, len(cases), [])

    for case in cases:
        req_id = case["id"]
        inp = case["input"]
        expected = case["expected_outcome"]
        expect_unclassified = case.get("expect_unclassified", False)

        decision = fast_router.classify_offline(inp)
        deferred = decision.outcome == "UNCLASSIFIED"
        got = f"{decision.outcome} ({decision.rule})"

        if decision.outcome == expected or (expect_unclassified and deferred):
            score.passed += 1
            status = "PASS"
        elif deferred:
            score.deferred += 1
            status = "DEFER"
        else:
            score.confident_wrong += 1
            status = "FAIL"

        if status != "PASS":
            if expect_unclassified and expected != "UNCLASSIFIED":
                expected = f"UNCLASSIFIED or {expected}"
            score.failures.append(f"{req_id}: {status} expected {expected}, got {got} for '{inp}'")
        if verbose:
            print(f"  [{status}] {req_id}: '{inp[:40]}...' -> {got}")

    return score


def print_routing_score(label: str, score: RoutingScore) -> None:
    if not score.total:
        print(f"{label:<29}0 cases — absent")
        return
    rate = score.passed / score.total * 100
    print(f"{label:<29}{score.passed}/{score.total} ({rate:.1f}%)")
    print(f"  passed: {score.passed}  confident-wrong: {score.confident_wrong}  deferred: {score.deferred}")


def holdout_summary(holdout: RoutingScore) -> str:
    if not holdout.total:
        return "Holdout (not in the score above): absent"
    return (f"Holdout (not in the score above): passed {holdout.passed}/{holdout.total}, "
            f"confident-wrong {holdout.confident_wrong}, deferred {holdout.deferred}")


def closing_line(holdout: RoutingScore) -> str:
    """Printed when the strict checks passed; must not read as all-green if the holdout did not."""
    if holdout.confident_wrong:
        return (f"Eval Run Complete: NOT all green - the holdout has {holdout.confident_wrong} "
                "confident-wrong case(s). Only --strict-holdout makes that fail the run.")
    line = "Eval Run Complete: Zero regressions detected"
    if not holdout.total:
        return f"{line} (holdout: absent)."
    if holdout.deferred:
        return f"{line} outside the holdout (holdout: {holdout.deferred} deferred)."
    return f"{line}."


def main():
    parser = argparse.ArgumentParser(description="Agent Team Quantitative Eval Runner")
    parser.add_argument("--dataset", default=DEFAULT_DATASET, help="Path to benchmark.json")
    parser.add_argument("--offline", action="store_true", default=True, help="Run offline structural & deterministic evals")
    parser.add_argument("--live", action="store_true", help="Run live LLM inference evaluations")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show verbose eval output")
    parser.add_argument("--strict", action="store_true", default=False, help="Fail if any eval case fails")
    parser.add_argument("--strict-holdout", action="store_true", help="Fail if any holdout case fails or none exist")
    args = parser.parse_args()

    # A Windows console on cp1252 cannot print every case input.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    print("==================================================")
    print("      Agent Team Quantitative Eval Engine         ")
    print("==================================================")

    dataset = load_dataset(args.dataset)

    # 1. Structural & Prompt Invariant Evals
    print("\n--- 1. Evaluating Prompt Doctrines & Structural Invariants ---")
    s_passed, s_total, s_failures = eval_structural_invariants(dataset, verbose=args.verbose)
    s_rate = (s_passed / s_total * 100) if s_total > 0 else 0
    print(f"Structural Invariants Score: {s_passed}/{s_total} ({s_rate:.1f}%)")

    # 2. Routing Benchmark Evals
    print("\n--- 2. Evaluating Routing & Triage Benchmark ---")
    routing = eval_routing_benchmark(dataset, live=args.live, verbose=args.verbose)
    print_routing_score("Routing Benchmark Score:", routing)

    print("\n--- 3. Evaluating Routing Holdout ---")
    holdout = eval_routing_benchmark(dataset, live=args.live, verbose=args.verbose, key="routing_holdout")
    print_routing_score("Routing Holdout Score:", holdout)
    for f in holdout.failures:
        print(f"  - {f}")

    total_passed = s_passed + routing.passed
    total_evals = s_total + routing.total
    overall_rate = (total_passed / total_evals * 100) if total_evals > 0 else 0

    print("\n==================================================")
    print(f"OVERALL EVAL SCORE: {total_passed}/{total_evals} ({overall_rate:.1f}%)")
    print(holdout_summary(holdout))
    print("==================================================")

    failures = s_failures + routing.failures
    if failures:
        print("\nRegressions / Failed Checks:")
        for f in failures:
            print(f"  - {f}")

    holdout_failed = args.strict_holdout and (holdout.failures or not holdout.total)
    if holdout_failed:
        print("\n--strict-holdout: holdout cases failed or are absent.")
    if (args.strict and failures) or holdout_failed:
        sys.exit(1)

    if not failures:
        print(f"\n{closing_line(holdout)}")
    sys.exit(0)


if __name__ == "__main__":
    main()
