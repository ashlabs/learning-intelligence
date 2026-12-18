"""Prepare chronological learning histories from ASSISTments."""

import argparse
import csv
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

SKILL_MAP = {
    "47": "MATH-001",
    "311": "MATH-002",
    "277": "MATH-003",
    "280": "MATH-004",
    "279": "MATH-005",
    "61": "MATH-006",
    "67": "MATH-006",
    "310": "MATH-007",
    "34": "MATH-008",
}

CRITERION_STREAK = 3


def complete_history(rows):
    """Verify complete chronological histories for each source skill."""
    try:
        ordered = sorted(rows, key=lambda row: int(row["order_id"]))
        order_ids = [int(row["order_id"]) for row in ordered]

        if len(order_ids) != len(set(order_ids)):
            return False

        opportunities = defaultdict(list)

        for row in ordered:
            if not row["problem_id"]:
                return False

            opportunities[row["skill_id"]].append(int(row["opportunity_original"]))

        return all(
            values == list(range(1, len(values) + 1))
            for values in opportunities.values()
        )

    except (ValueError, TypeError):
        return False


def replay_history(rows):
    """Reconstruct learner-skill progress in chronological order."""
    seen_items = set()
    eligible_count = 0
    streak = 0
    first_criterion = None

    for row in sorted(rows, key=lambda row: int(row["order_id"])):
        item = row["problem_id"]
        correct = row["correct"]

        try:
            valid_attempt = int(row["attempt_count"]) >= 1
        except (ValueError, TypeError):
            valid_attempt = False

        eligible = (
            item not in seen_items
            and row["first_action"] == "0"
            and valid_attempt
            and correct in {"0", "1"}
        )

        seen_items.add(item)

        if eligible:
            eligible_count += 1

        streak = streak + 1 if eligible and correct == "1" else 0

        if first_criterion is None and streak == CRITERION_STREAK:
            first_criterion = eligible_count

        yield {
            "learner_id": row["user_id"],
            "skill_code": SKILL_MAP[row["skill_id"]],
            "source_skill_id": row["skill_id"],
            "order_id": row["order_id"],
            "problem_id": item,
            "eligible": int(eligible),
            "correct": correct if eligible else "",
            "eligible_opportunities": eligible_count,
            "current_streak": streak,
            "first_criterion_opportunity": first_criterion,
        }


def prepare(dataset, output):
    histories = defaultdict(list)
    incomplete = set()
    statistics = defaultdict(Counter)
    raw_count = 0

    with dataset.open(encoding="cp1252", newline="") as source:
        for row in csv.DictReader(source):
            raw_count += 1

            if row["original"] != "1":
                continue

            skill_ids = row["skill_id"].split("_")

            if len(skill_ids) > 1:
                for skill_id in skill_ids:
                    if skill_id in SKILL_MAP:
                        incomplete.add((row["user_id"], SKILL_MAP[skill_id]))
                continue

            skill_code = SKILL_MAP.get(row["skill_id"])

            if skill_code is None:
                continue

            if not row["user_id"]:
                raise ValueError("Missing learner identity")

            histories[(row["user_id"], skill_code)].append(row)
            statistics[skill_code]["selected_rows"] += 1

    output.parent.mkdir(parents=True, exist_ok=True)
    clean_learners = set()

    with output.open("w", encoding="utf-8", newline="") as target:
        writer = None

        for (learner_id, skill_code), rows in sorted(histories.items()):
            stats = statistics[skill_code]

            if (learner_id, skill_code) in incomplete:
                stats["excluded_multiskill_histories"] += 1
                continue

            if not complete_history(rows):
                stats["excluded_incomplete_histories"] += 1
                continue

            clean_learners.add(learner_id)
            stats["clean_histories"] += 1

            for record in replay_history(rows):
                if writer is None:
                    writer = csv.DictWriter(target, fieldnames=list(record))
                    writer.writeheader()

                writer.writerow(record)

                stats["clean_rows"] += 1
                stats["eligible_opportunities"] += record["eligible"]

            if record["first_criterion_opportunity"] is not None:
                stats["criterion_attained_histories"] += 1

    if writer is None:
        raise ValueError("No usable learner-skill histories")

    with dataset.open("rb") as source:
        checksum = hashlib.file_digest(source, "sha256").hexdigest()

    print(f"Dataset SHA256: {checksum}")
    print(f"Raw interactions: {raw_count}")
    print(f"Clean learners: {len(clean_learners)}")

    print("\nPER-SKILL STATISTICS")

    totals = Counter()

    for skill_code, stats in sorted(statistics.items()):
        print(skill_code, dict(stats))
        totals.update(stats)

    print("\nTOTALS")
    for name, value in sorted(totals.items()):
        print(f"{name}: {value}")

    print(f"\nOutput: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    prepare(args.dataset, args.output)
