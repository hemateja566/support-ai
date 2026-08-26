"""Evaluation primitives: checks, scoring, and the optional LLM-as-judge.

Each check returns a CheckResult. A TestCase aggregates checks into
pass/fail plus a continuous quality score in [0, 1].
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Callable

CheckFn = Callable[[], "CheckResult"]


@dataclass
class CheckResult:
    name: str
    passed: bool
    weight: float = 1.0
    detail: str = ""


@dataclass
class TestCaseResult:
    suite: str
    case_id: str
    description: str
    adversarial: bool
    passed: bool
    quality_score: float
    checks: list[CheckResult] = field(default_factory=list)
    error: str | None = None
    latency_s: float = 0.0

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


def check(name: str, passed: bool, detail: str = "", weight: float = 1.0) -> CheckResult:
    return CheckResult(name=name, passed=bool(passed), detail=detail, weight=weight)


def score_checks(checks: list[CheckResult]) -> tuple[bool, float]:
    """Weighted pass/fail + continuous score. Hard-fails if any critical (weight>=2) fails."""
    if not checks:
        return False, 0.0
    total_w = sum(c.weight for c in checks)
    got = sum(c.weight for c in checks if c.passed)
    score = got / total_w if total_w else 0.0
    hard_fail = any((not c.passed) and c.weight >= 2 for c in checks)
    return (not hard_fail) and score >= 0.75, round(score, 3)


# --------------------------------------------------------------- LLM-as-judge
JUDGE_PROMPT = """You are an exacting QA judge for an internal AI support tool.
Rate the OUTPUT below against the CRITERIA on a scale of 0.0 to 1.0.
Be conservative: 1.0 only if fully satisfying every criterion; 0.5 if roughly half met.

CRITERIA:
{criteria}

OUTPUT TO JUDGE:
{output}

Respond with ONLY JSON: {{"score": <float>, "justification": "<one sentence>"}}"""


def llm_judge(criteria: str, output: str) -> tuple[float, str]:
    """Returns (score, justification). Falls back to 0.5/neutral if LLM unavailable."""
    from support_ai.config import SETTINGS
    from support_ai.llm import LLMUnavailableError, extract_json, get_client

    client = get_client()
    try:
        resp = client.complete(
            [{"role": "user", "content": JUDGE_PROMPT.format(criteria=criteria, output=output[:3000])}],
            temperature=0.0,
            max_tokens=150,
            seed=SETTINGS.seed,
            cache_key_extra="llm-judge",
        )
        parsed = extract_json(resp.content)
        return max(0.0, min(1.0, float(parsed.get("score", 0)))), str(parsed.get("justification", ""))
    except (LLMUnavailableError, ValueError):
        return 0.5, "judge unavailable (no LLM configured); neutral default"


def llm_judge_check(name: str, criteria: str, output: str, threshold: float = 0.7,
                    weight: float = 1.0) -> CheckResult:
    score, justification = llm_judge(criteria, output)
    return check(name, score >= threshold,
                 f"judge_score={score:.2f} ({justification})", weight=weight)


# ------------------------------------------------------------------- reporter
class Harness:
    def __init__(self) -> None:
        self.results: list[TestCaseResult] = []

    def run_case(self, suite: str, case_id: str, description: str,
                 case_fn: Callable[[], list[CheckResult]], *, adversarial: bool = False,
                 expect_failure: bool = False) -> TestCaseResult:
        """expect_failure=True means the *pipeline* should raise — used by adversarial cases."""
        import time

        started = time.perf_counter()
        try:
            checks = case_fn()
            passed, score = score_checks(checks)
            err = None
        except Exception as err:  # noqa: BLE001
            checks = []
            passed, score = expect_failure, (1.0 if expect_failure else 0.0)
            err = f"{type(err).__name__}: {err}"
        result = TestCaseResult(
            suite=suite, case_id=case_id, description=description, adversarial=adversarial,
            passed=passed, quality_score=score, checks=checks,
            error=err, latency_s=round(time.perf_counter() - started, 3),
        )
        self.results.append(result)
        return result


def summarise(results: list[TestCaseResult]) -> dict:
    suites = sorted({r.suite for r in results})
    summary = {"total_cases": len(results),
               "passed": sum(1 for r in results if r.passed),
               "mean_quality": round(sum(r.quality_score for r in results) / len(results), 3) if results else 0.0,
               "suites": {}}
    for s in suites:
        sub = [r for r in results if r.suite == s]
        summary["suites"][s] = {
            "cases": len(sub),
            "passed": sum(1 for r in sub if r.passed),
            "mean_quality": round(sum(r.quality_score for r in sub) / len(sub), 3),
            "adversarial_cases": sum(1 for r in sub if r.adversarial),
        }
    return summary


def write_report(results: list[TestCaseResult], out_json: str, out_md: str,
                 meta: dict | None = None) -> None:
    dicts = [r.to_dict() for r in results]
    report = {
        "meta": meta or {},
        "summary": summarise(results),
        "results": dicts,
    }
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)

    lines = ["# Evaluation Report", ""]
    if meta:
        for k, v in meta.items():
            lines.append(f"- **{k}:** {v}")
        lines.append("")
    s = report["summary"]
    lines += [
        f"## Summary — {s['passed']}/{s['total_cases']} passed · mean quality {s['mean_quality']}",
        "",
        "| Suite | Cases | Passed | Mean quality |",
        "|-------|-------|--------|--------------|",
    ]
    for suite_name, st in s["suites"].items():
        lines.append(f"| {suite_name} | {st['cases']} | {st['passed']} | {st['mean_quality']} |")
    lines += ["", "## Case detail", "", "| Suite | Case | Adv | Passed | Score | Latency (s) | Failed checks |", "|---|---|---|---|---|---|---|"]
    for r in dicts:
        failed = ", ".join(c["name"] for c in r["checks"] if not c["passed"]) or ("error: " + r["error"] if r["error"] else "—")
        lines.append(
            f"| {r['suite']} | {r['case_id']} | {'⚠️' if r['adversarial'] else ''} "
            f"| {'✅' if r['passed'] else '❌'} | {r['quality_score']:.2f} | {r['latency_s']:.2f} | {failed} |"
        )
    with open(out_md, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
