"""Final capstone evaluation: 8 skills x 3 difficulties, one live numeric job per cell.

Run from the repository root using the Assessment virtual environment.
Copy the Authorization request header from a signed-in owner session to the
macOS clipboard. Credentials are never written to the report.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx2

CURRICULUM_ID = "a3a25586-8531-430b-928c-6bc0ed0c9e5e"
REVISION = 15
CURRICULUM_API = "http://127.0.0.1:8002/api/v1"
ASSESSMENT_API = "http://127.0.0.1:8005/api/v1"
SKILLS = tuple(f"MATH-{number:03d}" for number in range(1, 9))
LEVELS = ("foundational", "standard", "advanced")
TERMINAL = {"succeeded", "failed"}


def now() -> str:
    return datetime.now(UTC).isoformat()


def clipboard_token() -> str:
    value = subprocess.check_output(["pbpaste"], text=True).strip()
    value = re.sub(r"^authorization:\s*", "", value, flags=re.IGNORECASE)
    value = re.sub(r"^bearer\s+", "", value, flags=re.IGNORECASE)
    if not re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", value):
        raise RuntimeError("Clipboard does not contain an access token.")
    return value


class AuthorizedAPI:
    def __init__(self) -> None:
        self.client = httpx2.Client(
            timeout=30, follow_redirects=False, trust_env=False
        )
        self.refresh()

    def refresh(self) -> None:
        input(
            "Copy a fresh Authorization request header from your signed-in "
            "browser to the clipboard, then press Enter here: "
        )
        self.client.headers["Authorization"] = f"Bearer {clipboard_token()}"

    def request(self, method: str, url: str, **kwargs) -> dict:
        response = self.client.request(method, url, **kwargs)
        if response.status_code == 401:
            print("Authorization expired. Existing job IDs are preserved.", flush=True)
            self.refresh()
            response = self.client.request(method, url, **kwargs)
        if not 200 <= response.status_code < 300:
            raise RuntimeError(f"{method} {url}: HTTP {response.status_code}")
        return response.json()


def save_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    temp.replace(path)


def make_cases(published: dict) -> list[dict]:
    curriculum = published["curriculum"]
    if (
        curriculum["curriculum_id"] != CURRICULUM_ID
        or curriculum["draft_revision"] != REVISION
        or curriculum["status"] != "approved"
    ):
        raise RuntimeError("Expected the published Grade 7 Mathematics revision 15.")

    objectives = {
        obj["objective_id"]: obj
        for unit in published["structure"]["units"]
        for topic in unit["topics"]
        for obj in topic["objectives"]
    }
    targets = {}
    for resolution in published["skill_mappings"]["objectives"]:
        if resolution["resolution_status"] != "mapped":
            continue
        objective = objectives[resolution["objective_id"]]
        for mapping in resolution["mappings"]:
            code = mapping["skill_code"]
            if (
                code in SKILLS
                and mapping["review_status"] == "approved"
                and mapping["skill_status"] == "active"
                and mapping["alignment_type"] == "direct"
            ):
                if code in targets:
                    raise RuntimeError(f"Ambiguous direct mapping for {code}")
                targets[code] = (objective, mapping)
    if set(targets) != set(SKILLS):
        raise RuntimeError(f"Missing direct skills: {sorted(set(SKILLS) - targets.keys())}")

    cases = []
    for code in SKILLS:
        objective, mapping = targets[code]
        for level in LEVELS:
            cases.append(
                {
                    "case": f"{code}/{level}",
                    "skill": code,
                    "objective_title": objective["title"],
                    "published_source_references": objective["source_references"],
                    "request": {
                        "curriculum_id": CURRICULUM_ID,
                        "curriculum_revision": REVISION,
                        "objective_id": objective["objective_id"],
                        "skill_id": mapping["skill_id"],
                        "difficulty": level,
                        "question_type": "numeric",
                    },
                    "job_id": None,
                    "job": None,
                    "item": None,
                    "checks": None,
                }
            )
    return cases


def reference_set(refs: list[dict]) -> set[tuple]:
    return {(ref["source_id"], ref["segment_id"]) for ref in refs}


def item_checks(case: dict, item: dict) -> dict:
    expected = case["request"]
    verification = item.get("verification_metadata") or {}
    generation = item.get("generation_metadata") or {}
    refs = reference_set(item["source_references"])
    sources = reference_set(generation.get("sources") or [])
    grounding = generation.get("grounding_mode")
    return {
        "validated_ai_item": item["status"] == "validated"
        and item["origin"] == "ai_generated",
        "matching_scope_and_format": all(
            item[key] == value for key, value in expected.items()
        ),
        "verified_answer": verification.get("status") == "validated"
        and verification.get("reason") == "answer_verified",
        "difficulty_matches": verification.get("classified_difficulty")
        == expected["difficulty"],
        "skill_and_alignment_match": verification.get("classification_skill_code")
        == case["skill"] and verification.get("alignment_type") == "direct",
        "deterministic_answer_key": generation.get("answer_key_source")
        == "deterministic_solver",
        "source_provenance_consistent": refs <= reference_set(
            case["published_source_references"]
        ) and refs == sources and (
            (grounding == "source_excerpts" and bool(refs))
            or (grounding == "published_objective" and not refs)
        ),
        "linked_to_job": generation.get("job_id") == case["job_id"],
    }


def observe_case(api: AuthorizedAPI, case: dict, report: dict, output: Path) -> None:
    # Persist immediately: polling can resume without reissuing known jobs.
    if not case["job_id"]:
        case["scheduling_started_at"] = now()
        save_report(output, report)
        job = api.request(
            "POST", f"{ASSESSMENT_API}/assessment-items/generate", json=case["request"]
        )
        case["job_id"] = job["job_id"]
        case["job"] = job
        save_report(output, report)
        print(f"{case['case']}: scheduled {case['job_id']}", flush=True)

    deadline = time.monotonic() + 600
    previous = None
    while True:
        job = api.request("GET", f"{ASSESSMENT_API}/generation-jobs/{case['job_id']}")
        case["job"] = job
        status = job["status"]
        marker = (status, job["attempt_count"])
        if marker != previous:
            print(f"{case['case']}: {status}; attempts={job['attempt_count']}", flush=True)
            save_report(output, report)
            previous = marker
        if status in TERMINAL:
            break
        if time.monotonic() > deadline:
            raise RuntimeError("Polling timed out. Resume the same report, not a new run.")
        time.sleep(2)

    if not all(job[key] == value for key, value in case["request"].items()):
        raise RuntimeError(f"Job scope mismatch in {case['case']}")

    if status == "succeeded":
        item = api.request(
            "GET", f"{ASSESSMENT_API}/assessment-items/{job['result_item_id']}"
        )
        # Keep the evidence required for evaluation, not the owner account ID.
        case["item"] = {
            key: value for key, value in item.items() if key != "created_by_account_id"
        }
        case["checks"] = item_checks(case, item)
        save_report(output, report)
        if not all(case["checks"].values()):
            raise RuntimeError(f"Admission invariant failed for {case['case']}: {case['checks']}")
        print("  " + item["question_content"]["prompt"], flush=True)
    else:
        reasons = [attempt.get("reason") for attempt in job["attempt_diagnostics"]]
        print(f"  Failure: {job['error_code']}; reasons={reasons}", flush=True)
        save_report(output, report)
        if job["error_code"] != "attempts_exhausted":
            raise RuntimeError(
                "Operational failure recorded; investigate before resuming the suite."
            )


def finished(case: dict) -> bool:
    job = case.get("job") or {}
    return job.get("status") == "failed" or (
        job.get("status") == "succeeded"
        and case.get("item") is not None
        and case.get("checks") is not None
        and all(case["checks"].values())
    )


def summarize(report: dict) -> None:
    cases = report["cases"]
    completed = [case for case in cases if finished(case)]
    success = [
        case for case in completed
        if case["job"]["status"] == "succeeded"
    ]
    counters = Counter(
        diagnostic.get("reason", "unknown")
        for case in completed
        for diagnostic in case["job"]["attempt_diagnostics"]
        if diagnostic.get("status") != "validated"
    )
    grounding = Counter(
        case["item"]["generation_metadata"]["grounding_mode"] for case in success
    )
    durations = [
        (
            datetime.fromisoformat(case["job"]["completed_at"])
            - datetime.fromisoformat(case["job"]["started_at"])
        ).total_seconds()
        for case in completed
        if case["job"]["started_at"] and case["job"]["completed_at"]
    ]
    summary = {
        "planned": len(cases),
        "completed": len(completed),
        "verified_questions": len(success),
        "first_attempt_success": sum(case["job"]["attempt_count"] == 1 for case in success),
        "failed_jobs": len(completed) - len(success),
        "grounding_modes": dict(grounding),
        "rejection_reasons": dict(counters),
        "median_job_processing_seconds": round(statistics.median(durations), 3)
        if durations else None,
        "by_difficulty": {
            level: {
                "planned": len(SKILLS),
                "verified": sum(case["request"]["difficulty"] == level for case in success),
            }
            for level in LEVELS
        },
    }
    report["summary"] = summary
    print("\nGENERATION EVALUATION SUMMARY")
    print(json.dumps(summary, indent=2))
    print("\nSkill       Foundational Standard     Advanced")
    indexed = {case["case"]: case for case in cases}
    for code in SKILLS:
        statuses = []
        for level in LEVELS:
            case = indexed[f"{code}/{level}"]
            if case in success:
                statuses.append("PASS")
            elif finished(case):
                statuses.append("FAIL")
            else:
                statuses.append("PENDING")
        print(f"{code:<12}" + "".join(f"{status:<13}" for status in statuses))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path,
        default=Path("docs/evaluation/results/assessment-generation-final.json")
    )
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

    if args.output.exists():
        if not args.resume:
            raise RuntimeError("Report exists. Use --resume to preserve the original run.")
        report = json.loads(args.output.read_text())
        if report["implementation_commit"] != commit:
            raise RuntimeError("Implementation commit changed. Do not mix evaluation runs.")
        # A lost POST response may have created a job: do not silently rerun it.
        for case in report["cases"]:
            if case.get("scheduling_started_at") and not case["job_id"]:
                raise RuntimeError(
                    f"Uncertain scheduling outcome for {case['case']}. Resolve before resuming."
                )
        api = AuthorizedAPI()
    else:
        if args.resume:
            raise RuntimeError("No report exists to resume.")
        api = AuthorizedAPI()
        published = api.request(
            "GET", f"{CURRICULUM_API}/curricula/{CURRICULUM_ID}/published"
        )
        report = {
            "evaluation": "numeric-generation-coverage-v1",
            "implementation_commit": commit,
            "started_at": now(),
            "curriculum_id": CURRICULUM_ID,
            "curriculum_revision": REVISION,
            "curriculum_title": published["curriculum"].get("title"),
            "method": "One new job per direct skill/difficulty; existing bounded retries; "
            "current inventory/duplicate policy; no manual retries or difficulty fallback.",
            "cases": make_cases(published),
        }
        save_report(args.output, report)

    try:
        for case in report["cases"]:
            if not finished(case):
                observe_case(api, case, report, args.output)
    finally:
        summarize(report)
        if all(finished(case) for case in report["cases"]):
            report["completed_at"] = now()
        save_report(args.output, report)
        print(f"Report: {args.output}")
        api.client.close()


if __name__ == "__main__":
    main()
