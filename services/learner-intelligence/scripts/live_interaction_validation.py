"""Live validation with deterministic synthetic assessment outcomes."""

from argparse import ArgumentParser
from collections import Counter
from datetime import UTC, datetime, timedelta
from getpass import getpass
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx2

from app.core.config import CurriculumIntelligenceSettings
from app.integrations.curriculum_intelligence import (
    resolve_associated_curriculum,
)

parser = ArgumentParser()

for name in (
    "learner_id",
    "grade_context",
    "grade_association",
    "bennett_context",
    "bennett_association",
):
    parser.add_argument(name, type=UUID)

parser.add_argument("--outbox-validation", action="store_true")

args = parser.parse_args()

user_token = (Path.home() / ".li-access-token").read_text().strip()

response = httpx2.post(
    "http://localhost:8080/realms/learning-intelligence/protocol/openid-connect/token",
    data={
        "grant_type": "client_credentials",
        "client_id": "assessment-service",
        "client_secret": getpass("Assessment client secret: "),
    },
    timeout=15,
)

response.raise_for_status()
service_token = response.json()["access_token"]

write_headers = {
    "Authorization": f"Bearer {service_token}",
    "X-Learner-Authorization": f"Bearer {user_token}",
}

read_headers = {"Authorization": f"Bearer {user_token}"}

settings = CurriculumIntelligenceSettings(base_url="http://localhost:8002")

grade = resolve_associated_curriculum(
    user_token,
    settings,
    args.learner_id,
    args.grade_context,
    args.grade_association,
)

bennett = resolve_associated_curriculum(
    user_token,
    settings,
    args.learner_id,
    args.bennett_context,
    args.bennett_association,
)


def eligible_mappings(associated, alignment):
    return [
        (objective, mapping)
        for objective in associated.published.skill_mappings.objectives
        for mapping in objective.mappings
        if objective.resolution_status == "mapped"
        and mapping.alignment_type == alignment
        and mapping.review_status == "approved"
        and mapping.skill_status == "active"
    ]


direct = {
    mapping.skill_id: (objective, mapping)
    for objective, mapping in eligible_mappings(grade, "direct")
}

partial_objective, partial_mapping = next(
    (objective, mapping)
    for objective, mapping in eligible_mappings(bennett, "partial")
    if mapping.skill_id in direct
)

direct_objective, direct_mapping = direct[partial_mapping.skill_id]

unsupported = next(
    objective
    for objective in bennett.published.skill_mappings.objectives
    if objective.resolution_status == "unsupported"
)

skill_code = direct_mapping.skill_code


def deterministic_id(kind, number):
    return str(
        uuid5(
            NAMESPACE_URL,
            f"li-validation-v1/{args.learner_id}/{kind}/{number}",
        )
    )


def payload(associated, objective, mapping, number, correct=True):
    curriculum = associated.published.curriculum

    return {
        "assessment_attempt_id": deterministic_id("attempt", number),
        "learner_id": str(args.learner_id),
        "context_id": str(associated.association.learning_context_id),
        "curriculum_association_id": str(associated.association.curriculum_association_id),
        "curriculum_id": str(curriculum.curriculum_id),
        "curriculum_revision": curriculum.draft_revision,
        "objective_id": str(objective.objective_id),
        "item_id": deterministic_id("item", number),
        "activity_type": "practice",
        "grading_verified": True,
        "is_correct": correct,
        "assistance_status": "independent",
        "occurred_at": (datetime(2026, 12, 17, tzinfo=UTC) + timedelta(minutes=number)).isoformat(),
        "skill_outcomes": (
            [{"skill_id": str(mapping.skill_id), "is_correct": True}] if mapping else []
        ),
    }


api = "http://localhost:8003/api/v1"
write_url = f"{api}/internal/learning-interactions"
read_url = f"{api}/learners/{args.learner_id}/skills/{skill_code}"


def submit(data, headers=write_headers, expected=200):
    response = httpx2.post(
        write_url,
        json=data,
        headers=headers,
        timeout=15,
    )

    assert response.status_code == expected, response.text
    return response.json()


if args.outbox_validation:
    objective, mapping = next(
        (objective, mapping)
        for objective, mapping in eligible_mappings(grade, "direct")
        if mapping.skill_code != skill_code
    )

    result = submit(payload(grade, objective, mapping, 6))

    assert result["attributed_skill_count"] == 1

    print("Synthetic interaction committed:", result["interaction_id"])
    print("Skill:", mapping.skill_code)

    raise SystemExit(0)


first = payload(grade, direct_objective, direct_mapping, 1)

submit(first, headers=read_headers, expected=403)
print("Frontend submission denied: PASS")

submit(
    first,
    headers={"Authorization": f"Bearer {service_token}"},
    expected=401,
)
print("Missing delegated token rejected: PASS")

original = submit(first)
assert submit(first) == original
print("Idempotent replay: PASS")

submit({**first, "is_correct": False}, expected=409)
print("Conflicting attempt rejected: PASS")

for number in (2, 3):
    result = submit(payload(grade, direct_objective, direct_mapping, number))
    assert result["attributed_skill_count"] == 1

print("Three direct interactions: PASS")

result = submit(
    payload(
        bennett,
        partial_objective,
        partial_mapping,
        4,
        correct=False,
    )
)
assert result["attributed_skill_count"] == 1
print("Explicit partial skill evidence: PASS")

result = submit(payload(bennett, unsupported, None, 5))
assert result["attributed_skill_count"] == 0
print("Unsupported objective retained without skill evidence: PASS")

response = httpx2.get(read_url, headers=read_headers, timeout=15)
response.raise_for_status()

state = response.json()

assert state["total_evidence_count"] == 4
assert state["eligible_opportunity_count"] == 4
assert state["current_correct_streak"] == 4
assert state["criterion_attained_opportunity"] == 3

print(f"\nSkill: {skill_code}")
print(f"Total evidence: {state['total_evidence_count']}")
print(f"Eligible opportunities: {state['eligible_opportunity_count']}")
print(f"First criterion attainment: {state['criterion_attained_opportunity']}")

response = httpx2.get(
    f"{read_url}/evidence",
    headers=read_headers,
    timeout=15,
)
response.raise_for_status()

coverage = Counter(item["alignment_type"] for item in response.json()["items"])

assert dict(coverage) == {"direct": 3, "partial": 1}

print(f"Evidence provenance: {dict(coverage)}")
print("\nLive interaction validation: PASS")
