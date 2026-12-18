"""Generate supervised learning pace prediction examples."""

import argparse
import csv
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path

HORIZONS = (3, 5)
MIN_ELIGIBLE_OPPORTUNITIES = 3
EXCLUDED_SKILLS = {"MATH-008"}


def outcome_label(current, final, attainment, horizon):
    """Return a binary label or None for an unobserved outcome."""
    if attainment is not None and 0 < attainment - current <= horizon:
        return 1

    if final - current >= horizon:
        return 0

    return None


def build_examples(rows):
    """Generate prediction snapshots from one learner-skill history."""
    if rows[0]["skill_code"] in EXCLUDED_SKILLS:
        return

    final_eligible = int(rows[-1]["eligible_opportunities"])
    final_attainment = rows[-1]["first_criterion_opportunity"]

    attainment = int(final_attainment) if final_attainment not in ("", None) else None

    eligible_correct = 0

    for total_evidence, row in enumerate(rows, start=1):
        if int(row["eligible"]) == 0:
            continue

        eligible_correct += int(row["correct"])
        eligible_count = int(row["eligible_opportunities"])

        if eligible_count < MIN_ELIGIBLE_OPPORTUNITIES:
            continue

        if row["first_criterion_opportunity"] not in ("", None):
            continue

        example = {
            "learner_id": row["learner_id"],
            "skill_code": row["skill_code"],
            "eligible_opportunities": eligible_count,
            "eligible_accuracy": eligible_correct / eligible_count,
            "current_streak": int(row["current_streak"]),
            "eligible_fraction": eligible_count / total_evidence,
        }

        for horizon in HORIZONS:
            example[f"label_{horizon}"] = outcome_label(
                eligible_count,
                final_eligible,
                attainment,
                horizon,
            )

        yield example


def generate(source, output):
    statistics = defaultdict(Counter)
    learners = set()
    example_count = 0

    output.parent.mkdir(parents=True, exist_ok=True)

    with (
        source.open(encoding="utf-8", newline="") as histories,
        output.open("w", encoding="utf-8", newline="") as target,
    ):
        writer = None

        groups = groupby(
            csv.DictReader(histories),
            key=lambda row: (row["learner_id"], row["skill_code"]),
        )

        for _, group in groups:
            for example in build_examples(list(group)):
                if writer is None:
                    writer = csv.DictWriter(target, fieldnames=list(example))
                    writer.writeheader()

                writer.writerow(example)
                learners.add(example["learner_id"])
                example_count += 1

                for horizon in HORIZONS:
                    label = example[f"label_{horizon}"]
                    statistics[(example["skill_code"], horizon)][label] += 1

    print(f"Learners: {len(learners)}")
    print(f"Prediction examples: {example_count}")

    totals = defaultdict(Counter)

    print("\nPER-SKILL LABEL DISTRIBUTION")

    for (skill, horizon), counts in sorted(statistics.items()):
        print(
            f"{skill} H={horizon}: "
            f"positive={counts[1]}, negative={counts[0]}, "
            f"unknown={counts[None]}"
        )
        totals[horizon].update(counts)

    print("\nHORIZON SUMMARY")

    for horizon, counts in sorted(totals.items()):
        known = counts[1] + counts[0]
        total = known + counts[None]

        print(
            f"H={horizon}: known={known}, "
            f"positive={counts[1]}, negative={counts[0]}, "
            f"unknown={counts[None]}, "
            f"unknown_rate={counts[None] / total:.2%}, "
            f"positive_rate={counts[1] / known:.2%}"
        )

    print(f"\nOutput: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    generate(args.source, args.output)
